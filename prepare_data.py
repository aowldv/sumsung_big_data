from pathlib import Path
import pandas as pd

# Пути к исходным данным
ROOT = Path("data/raw/full_dataset/clean")

# Папка для тестового набора
OUTPUT = Path("data/processed")
OUTPUT.mkdir(parents=True, exist_ok=True)

# Сколько записей берём для первого теста
LIMIT = 10_000

frames = []

for taxi_type in ["yellow", "green"]:
    files = sorted((ROOT / taxi_type).rglob("*.parquet"))

    print(f"\nОбработка {taxi_type.upper()}")

    for file in files:
        df = pd.read_parquet(file)

        # Добавляем тип такси для идентификации источника
        df["source_taxi_type"] = taxi_type

        frames.append(df)

        print(f"Прочитан файл: {file.name}, строк: {len(df):,}")

# Объединяем записи
data = pd.concat(frames, ignore_index=True)

# Перемешиваем данные, чтобы в тесте были оба типа такси
data = data.sample(frac=1, random_state=42).reset_index(drop=True)

# Выбираем 10 000 записей
test_data = data.head(LIMIT).copy()

# Сохраняем тестовый набор
parquet_path = OUTPUT / "taxi_test_10000.parquet"
csv_path = OUTPUT / "taxi_test_10000.csv"

test_data.to_parquet(parquet_path, index=False)
test_data.to_csv(csv_path, index=False)

print("\n" + "=" * 45)
print("ПОДГОТОВКА ЗАВЕРШЕНА")
print("=" * 45)
print("Всего объединено строк:", f"{len(data):,}")
print("Тестовых строк:", f"{len(test_data):,}")
print("Yellow в тесте:", (test_data["source_taxi_type"] == "yellow").sum())
print("Green в тесте:", (test_data["source_taxi_type"] == "green").sum())
print("Parquet:", parquet_path)
print("CSV:", csv_path)
print("\nРазмер Parquet:", f"{parquet_path.stat().st_size / 1024 / 1024:.2f} MB")
