import os
import shutil
import time
import subprocess
from influxdb_client import InfluxDBClient, Point, WriteOptions
from influxdb_client.client.write_api import SYNCHRONOUS

OUTPUT_DIR = "./influx_bench_blocks"
INFLUX_DATA_DIR = "./influx_data/engine/data" # Папка, где лежат бакеты и TSM-файлы

# Дефолтные параметры для стенда
TOKEN = "my-super-secret-admin-token-for-dedup-bench-12345"
ORG = "bench_org"
BUCKET = "bench_bucket"
URL = "http://127.0.0.1:8086"

def setup_influx():
    """Производит первичную настройку администратора InfluxDB через системный CLI."""
    print("[+] Первичная инициализация профиля InfluxDB...")
    cmd = f"influx setup --force --username admin --password adminpassword --token {TOKEN} --org {ORG} --bucket {BUCKET}"
    subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def generate_metrics(write_api):
    """Генерация трех разных типов трафика временных рядов."""
    start_time = int(time.time()) - 10000
    
    # 1. Сценарий: Высокий уровень дубликатов в полях и тегах
    print("    [1/3] Запись повторяющихся паттернов метрик...")
    for i in range(20000):
        # Чередуем строго фиксированные строки
        status = "OK_SYSTEM_OPERATIONAL_NORMAL" if i % 2 == 0 else "ERROR_SYSTEM_OVERHEATED_WARNING"
        point = Point("system_status") \
            .tag("host", "server_01") \
            .tag("region", "us-east") \
            .field("message", status) \
            .field("code", 200 if i % 2 == 0 else 500) \
            .time(start_time + i, write_precision="s")
        write_api.write(bucket=BUCKET, org=ORG, record=point)

    # 2. Сценарий: Денормализованная плоская структура (много тегов)
    print("    [2/3] Запись денормализованных тегов временных рядов...")
    for i in range(20000):
        point = Point("iot_sensors") \
            .tag("device_id", f"sensor_{i % 5}") \
            .tag("firmware", "v2.1.4") \
            .tag("location", "factory_floor_alpha") \
            .field("temperature", 22.5 + (i % 10) * 0.1) \
            .field("humidity", 45.2 + (i % 5) * 0.2) \
            .time(start_time + i, write_precision="s")
        write_api.write(bucket=BUCKET, org=ORG, record=point)

    # 3. Сценарий: Высокая энтропия (псевдослучайный шум)
    print("    [3/3] Запись случайного бинарного шума...")
    import random
    for i in range(5000):
        # Случайное число с плавающей точкой имитирует плохой объект для дедупликации
        point = Point("noise_data") \
            .tag("source", "random_generator") \
            .field("entropy_val", random.random()) \
            .time(start_time + i, write_precision="s")
        write_api.write(bucket=BUCKET, org=ORG, record=point)

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Инициализируем пользователя, если это первый запуск
    setup_influx()
    
    client = InfluxDBClient(url=URL, token=TOKEN, org=ORG)
    write_api = client.write_api(write_options=SYNCHRONOUS)
    
    print("\n--- Запуск генерации временных рядов в InfluxDB ---")
    generate_metrics(write_api)
    client.close()
    
    # КРИТИЧНО ДЛЯ INFLUXDB:
    # Данные хранятся в WAL (Write-Ahead Log) и преобразуются в TSM-файлы только при заполнении
    # или при корректной и чистой остановке сервера. Останавливаем сервер, чтобы зафиксировать .tsm
    print("\n[+] Останавливаем InfluxDB для принудительного сброса WAL -> TSM...")
    subprocess.run("kill $(cat ./influx_data/influxd.pid) && rm ./influx_data/influxd.pid", shell=True)
    time.sleep(5) # Даем движку базы время закрыть дескрипторы файлов
    
    print("\n[+] Поиск и сбор сырых .tsm файлов на диске...")
    # Файлы лежат по пути: influx_data/engine/data/wal_или_data/bucket_id/autogen/
    # Пройдемся рекурсивно по папке движка и соберем все .tsm
    tsm_counter = 0
    for root, dirs, files in os.walk(INFLUX_DATA_DIR):
        for file in files:
            if file.endswith(".tsm"):
                src_file = os.path.join(root, file)
                dest_file = os.path.join(OUTPUT_DIR, f"influx_timeseries_chunk_{tsm_counter}.tsm.raw")
                
                shutil.copy(src_file, dest_file)
                size_kb = os.path.getsize(dest_file) // 1024
                print(f"    Сохранено: {dest_file} ({size_kb} KB)")
                tsm_counter += 1
                
    if tsm_counter == 0:
        print("    [!] Предупреждение: .tsm файлы не найдены. Возможно, объем данных был слишком мал для создания полноценного TSM-блока.")
    else:
        print(f"\n[+] Сбор завершен. Успешно скопировано файлов: {tsm_counter}")
        
    # Запускаем сервер обратно для консистентности окружения
    print("[+] Перезапуск InfluxDB...")
    subprocess.run("influxd --bolt-path=./influx_data/influxd.bolt --engine-path=./influx_data/engine --http-bind-address=127.0.0.1:8086 > ./influx_data/stdout.log 2>&1 & echo $! > ./influx_data/influxd.pid", shell=True)

if __name__ == "__main__":
    main()
