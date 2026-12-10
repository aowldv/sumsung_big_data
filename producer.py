import json
import time
import pandas as pd
from kafka import KafkaProducer
from pathlib import Path

# Файл с тестовыми данными
DATA_FILE = Path("data/processed/taxi_test_10000.parquet")

# Подключение к Kafka
producer = KafkaProducer(
    bootstrap_servers="localhost:9092",
    value_serializer=lambda value: json.dumps(
        value, ensure_ascii=False, default=str
    ).encode("utf-8"),
    acks="all"
)

# Читаем подготовленный набор
data = pd.read_parquet(DATA_FILE)

print(f"Загружено записей: {len(data):,}")
print("Начинаем отправку в Kafka...")

sent = 0

try:
    for record in data.to_dict(orient="records"):
        producer.send("taxi-trips", value=record)
        sent += 1

        if sent % 1000 == 0:
            print(f"Отправлено: {sent:,}")

    producer.flush()

    print("\nОтправка завершена!")
    print(f"Всего отправлено: {sent:,}")

except Exception as error:
    print("Ошибка отправки:", error)

finally:
    producer.close()
