{
  description = "Стенд для сбора сырых TSM-файлов InfluxDB (Time Series)";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs { inherit system; };
      
      pythonEnv = pkgs.python3.withPackages (ps: [
        ps.influxdb-client 
      ]);
    in
    {
      devShells.${system}.default = pkgs.mkShell {
        buildInputs = [
          pkgs.cargo
          pkgs.rustc
          pkgs.influxdb2
          pkgs.influxdb2-cli
          pythonEnv
        ];

        shellHook = ''
          export INFLUX_DIR="$PWD/influx_data"
          export PORT=8086
          
          # Настройки агрессивного сброса кэша на диск в TSM-файлы
          export INFLUX_STORAGE_CACHE_SNAPSHOT_MEMORY_SIZE=16777216  # 16 MB
          export INFLUX_STORAGE_CACHE_SNAPSHOT_WRITE_COLD_DURATION=1s # 1 сек

          mkdir -p "$INFLUX_DIR/engine"

          echo "--------------------------------------------------------"
          echo " Доступные команды InfluxDB-стенда:"
          echo "   start-influx - Запустить локальный сервер InfluxDB"
          echo "   stop-influx  - Безопасно остановить сервер InfluxDB"
          echo "   run-bench    - Сгенерировать метрики и собрать .tsm файлы"
          echo "   run-entropy - Вычислить энтропию"
          echo "--------------------------------------------------------"

          alias start-influx="influxd --bolt-path=\$INFLUX_DIR/influxd.bolt --engine-path=\$INFLUX_DIR/engine --http-bind-address=127.0.0.1:\$PORT > \$INFLUX_DIR/stdout.log 2>&1 & echo \$! > \$INFLUX_DIR/influxd.pid && echo '[+] InfluxDB запущен в фоне.'"
          alias stop-influx="if [ -f \$INFLUX_DIR/influxd.pid ]; then kill \$(cat \$INFLUX_DIR/influxd.pid) && rm \$INFLUX_DIR/influxd.pid && echo '[+] InfluxDB остановлен.'; else echo '[!] PID-файл не найден.'; fi"
          alias run-bench="python collect_influx_blocks.py"
          alias run-entropy="cargo run --release --manifest-path=$PWD/entropy_analyzer/Cargo.toml --"
        '';
      };
    };
}
