import json
import math
import subprocess
from pathlib import Path

import pandas as pd
from kafka import KafkaConsumer

TOPIC = "taxi-trips"
LIMIT = 10_000
GROUP_ID = "taxi-consumer-test-10000"

OUTPUT = Path("data/processed")
OUTPUT.mkdir(parents=True, exist_ok=True)


def upload_to_hdfs(local_path, hdfs_directory):
    """Копирует файл в контейнер Hadoop и загружает его в HDFS."""
    filename = local_path.name
    container_path = f"/tmp/{filename}"

    subprocess.run(
        ["docker", "cp", str(local_path), f"namenode:{container_path}"],
        check=True
    )

    subprocess.run(
        [
            "docker", "compose", "exec", "-T", "namenode",
            "hdfs", "dfs", "-mkdir", "-p", hdfs_directory
        ],
        check=True
    )

    subprocess.run(
        [
            "docker", "compose", "exec", "-T", "namenode",
            "hdfs", "dfs", "-put", "-f",
            container_path, hdfs_directory
        ],
        check=True
    )

    print(f"Загружен в HDFS: {hdfs_directory}/{filename}")


consumer = KafkaConsumer(
    TOPIC,
    bootstrap_servers="localhost:9092",
    group_id=GROUP_ID,
    auto_offset_reset="earliest",
    enable_auto_commit=False,
    value_deserializer=lambda value: json.loads(value.decode("utf-8"))
)


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def validate(record):
    errors = []

    pickup = pd.to_datetime(
        record.get("pickup_datetime"), errors="coerce"
    )
    dropoff = pd.to_datetime(
        record.get("dropoff_datetime"), errors="coerce"
    )

    if pd.isna(pickup) or pd.isna(dropoff):
        errors.append("Некорректная дата")
    elif dropoff < pickup:
        errors.append("Время окончания раньше начала")

    fare = number(record.get("fare_amount"))
    distance = number(record.get("trip_distance"))
    total = number(record.get("total_amount"))

    if fare is None or fare < 0:
        errors.append("Некорректная стоимость поездки")

    if distance is None or distance < 0:
        errors.append("Некорректное расстояние")

    if total is None or total < 0:
        errors.append("Некорректная итоговая сумма")

    return errors


print("Consumer запущен.")
print("Ожидаем сообщения из Kafka...")

records = []
idle_seconds = 0

try:
    while len(records) < LIMIT and idle_seconds < 300:
        messages = consumer.poll(timeout_ms=1000, max_records=500)

        if not messages:
            idle_seconds += 1
            continue

        idle_seconds = 0

        for batch in messages.values():
            for message in batch:
                record = message.value
                errors = validate(record)

                record["validation_errors"] = "; ".join(errors)
                record["is_valid_by_consumer"] = len(errors) == 0

                records.append(record)

                if len(records) >= LIMIT:
                    break

            if len(records) >= LIMIT:
                break

        if len(records) % 1000 == 0:
            print(f"Получено записей: {len(records):,}")

    print("\nПолучено всего:", len(records))

    if not records:
        print("Сообщения не получены. Проверьте Producer и Kafka.")
    else:
        data = pd.DataFrame(records)

        valid = data[data["is_valid_by_consumer"]].copy()
        invalid = data[~data["is_valid_by_consumer"]].copy()

        valid_path = OUTPUT / "taxi_processed_10000.parquet"
        invalid_path = OUTPUT / "taxi_invalid_10000.parquet"

        valid.to_parquet(valid_path, index=False)
        invalid.to_parquet(invalid_path, index=False)

        print("\nКорректных записей:", len(valid))
        print("Некорректных записей:", len(invalid))

        if len(valid) > 0:
            upload_to_hdfs(valid_path, "/bigdata/processed")

        if len(invalid) > 0:
            upload_to_hdfs(invalid_path, "/bigdata/quarantine")

        consumer.commit()

        print("\nОбработка и загрузка завершены!")
        print("Данные сохранены в HDFS.")

finally:
    consumer.close()
