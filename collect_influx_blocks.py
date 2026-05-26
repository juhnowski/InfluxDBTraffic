import os
import shutil
import time
import subprocess
import random
import sys
import urllib.request
import signal

OUTPUT_DIR = os.path.abspath("./influx_bench_blocks")
INFLUX_BASE_DIR = os.path.abspath("./influx_data")
INFLUX_ENGINE_DIR = os.path.join(INFLUX_BASE_DIR, "engine")

os.environ["INFLUX_CONFIGS_PATH"] = os.path.join(INFLUX_BASE_DIR, "configs/config.toml")

TOKEN = f"bench-token-{random.randint(100000, 999999)}-super-secret-12345"
ORG = "bench_org"
BUCKET = "bench_bucket"
URL = "http://127.0.0.1:8086"

def ensure_influx_initialized():
    """Синхронно настраивает чистый инстанс InfluxDB по абсолютным путям."""
    bolt_path = os.path.join(INFLUX_BASE_DIR, "influxd.bolt")
    
    if os.path.exists(bolt_path):
        print("[!] Найден старый конфигурационный файл BoltDB. Очистка окружения...")
        pid_file = os.path.join(INFLUX_BASE_DIR, "influxd.pid")
        if os.path.exists(pid_file):
            try:
                with open(pid_file, "r") as f:
                    pid = f.read().strip()
                subprocess.run(f"kill -9 {pid}", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                os.remove(pid_file)
            except Exception:
                pass
        time.sleep(1)
        
        try: shutil.rmtree(INFLUX_BASE_DIR)
        except Exception: pass
        
    os.makedirs(INFLUX_ENGINE_DIR, exist_ok=True)
    os.makedirs(os.path.join(INFLUX_BASE_DIR, "configs"), exist_ok=True)

    print("[+] Запуск чистого демона InfluxDB...")
    cmd_run = (
        f"influxd --bolt-path={os.path.join(INFLUX_BASE_DIR, 'influxd.bolt')} "
        f"--sqlite-path={os.path.join(INFLUX_BASE_DIR, 'influxd.sqlite')} "
        f"--engine-path={INFLUX_ENGINE_DIR} "
        f"--http-bind-address=127.0.0.1:8086 > {os.path.join(INFLUX_BASE_DIR, 'stdout.log')} 2>&1 & "
        f"echo $! > {os.path.join(INFLUX_BASE_DIR, 'influxd.pid')}"
    )
    subprocess.run(cmd_run, shell=True)
    time.sleep(4) 

    print("[+] Первичная CLI-инициализация профиля...")
    cmd_setup = (
        f"influx setup --force --username admin --password adminpassword --token {TOKEN} "
        f"--org {ORG} --bucket {BUCKET} --host {URL} --configs-path {os.path.join(INFLUX_BASE_DIR, 'configs/config.toml')}"
    )
    res = subprocess.run(cmd_setup, shell=True, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[!] Ошибка инициализации InfluxDB CLI:\n{res.stderr}")
        sys.exit(1)
    print("[+] Инициализация успешно завершена. Токен авторизован.")
    time.sleep(1)

def generate_metrics(write_api):
    """Генерация и синхронная отправка пачек метрик."""
    from influxdb_client import Point
    start_time = int(time.time()) - 100000
    points = []

    print("    [1/3] Запись повторяющихся паттернов метрик (150k)...")
    for i in range(150000):
        status = "OK_SYSTEM_OPERATIONAL_NORMAL" if i % 2 == 0 else "ERROR_SYSTEM_OVERHEATED_WARNING"
        points.append(Point("system_status")
            .tag("host", f"server_{i % 5:02d}")
            .tag("region", "us-east")
            .field("message", status)
            .field("code", 200 if i % 2 == 0 else 500)
            .time(start_time + i, write_precision="s"))
        
        if len(points) >= 15000:
            write_api.write(bucket=BUCKET, org=ORG, record=points)
            points.clear()

    print("    [2/3] Запись денормализованных тегов временных рядов (150k)...")
    for i in range(150000):
        points.append(Point("iot_sensors")
            .tag("device_id", f"sensor_{i % 50}")
            .tag("firmware", f"v2.1.{i % 3}")
            .tag("location", "factory_floor_alpha")
            .field("temperature", 22.5 + (i % 10) * 0.1)
            .field("humidity", 45.2 + (i % 5) * 0.2)
            .time(start_time + i, write_precision="s"))
        
        if len(points) >= 15000:
            write_api.write(bucket=BUCKET, org=ORG, record=points)
            points.clear()

    print("    [3/3] Запись случайного бинарного шума (50k)...")
    for i in range(50000):
        points.append(Point("noise_data")
            .tag("source", "random_generator")
            .field("entropy_val", random.random())
            .time(start_time + i, write_precision="s"))
        
        if len(points) >= 15000:
            write_api.write(bucket=BUCKET, org=ORG, record=points)
            points.clear()
            
    if points:
        write_api.write(bucket=BUCKET, org=ORG, record=points)

    print("    [+] Все пакеты данных синхронно доставлены.")

def main():
    from influxdb_client import InfluxDBClient
    from influxdb_client.client.write_api import SYNCHRONOUS
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    ensure_influx_initialized()
    
    print("\n--- Запуск генерации временных рядов в InfluxDB ---")
    client = InfluxDBClient(url=URL, token=TOKEN, org=ORG)
    write_api = client.write_api(write_options=SYNCHRONOUS)
    
    try:
        generate_metrics(write_api)
    finally:
        write_api.close()
        client.close()
    
    # Вместо /debug/flush делаем чистое выключение базы,
    # заставляющее Storage Engine принудительно записать TSM-блоки на диск перед смертью
    pid_file = os.path.join(INFLUX_BASE_DIR, "influxd.pid")
    if os.path.exists(pid_file):
        print("\n[+] Отправляем сигнал SIGTERM для штатного закрытия и сброса кэша на диск...")
        with open(pid_file, "r") as f:
            pid = f.read().strip()
        
        # Отправляем SIGTERM (инфлюкс перехватывает его и запускает Graceful Shutdown с коммитом TSM)
        subprocess.run(f"kill -15 {pid}", shell=True)
        print("[+] Ожидание завершения коммитов базы данных на диск (до 10 секунд)...")
        for _ in range(20): 
            if not os.path.exists(f"/proc/{pid}"):
                break
            time.sleep(0.5)
        try: os.remove(pid_file)
        except OSError: pass

    print("\n[+] Сбор сырых блоков из рекурсивного обхода каталогов...")
    tsm_counter = 0
    
    # Добавляем расширенный список путей, включая скрытые каталоги, на случай если NixOS переопределил дефолты
    search_paths = [
        INFLUX_ENGINE_DIR,
        os.path.expanduser("~/.influxdbv2")
    ]
    
    for path in search_paths:
        if not os.path.exists(path):
            continue
        for root, dirs, files in os.walk(path):
            for file in files:
                # Хватаем вообще любые бинарные файлы данных (tsm, wal, или внутренние индексы бакетов)
                if file.endswith(".tsm") or file.endswith(".wal") or "engine/data" in root:
                    if file in ["influxd.bolt", "influxd.sqlite", "config.toml", "stdout.log", "influxd.pid"]:
                        continue
                        
                    src_file = os.path.join(root, file)
                    dest_file = os.path.join(OUTPUT_DIR, f"influx_chunk_{tsm_counter}_{file}.raw")
                    
                    try:
                        shutil.copy(src_file, dest_file)
                        size_kb = os.path.getsize(dest_file) // 1024
                        print(f"    [Успешно скопировано]: {file} -> {dest_file} ({size_kb} KB)")
                        tsm_counter += 1
                    except Exception:
                        pass
                
    if tsm_counter == 0:
        print("    [!] Предупреждение: Файлы данных не найдены.")
    else:
        print(f"\n[+] Сбор завершен. Успешно скопировано файлов: {tsm_counter}")
        
    print("[+] Перезапуск InfluxDB в стандартное окружение...")
    cmd_restart = (
        f"influxd --bolt-path={os.path.join(INFLUX_BASE_DIR, 'influxd.bolt')} "
        f"--sqlite-path={os.path.join(INFLUX_BASE_DIR, 'influxd.sqlite')} "
        f"--engine-path={INFLUX_ENGINE_DIR} "
        f"--http-bind-address=127.0.0.1:8086 > {os.path.join(INFLUX_BASE_DIR, 'stdout.log')} 2>&1 & "
        f"echo $! > {os.path.join(INFLUX_BASE_DIR, 'influxd.pid')}"
    )
    subprocess.run(cmd_restart, shell=True)

if __name__ == "__main__":
    main()
