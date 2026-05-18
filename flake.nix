{
  description = "Стенд для сбора сырых TSM-файлов InfluxDB (Time Series)";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux"; # Измените на aarch64-linux / x86_64-darwin, если у вас другая платформа
      pkgs = import nixpkgs { inherit system; };
      
      pythonEnv = pkgs.python3.withPackages (ps: [
        ps.influxdb-client # Официальный клиент для работы с InfluxDB v2/v3
      ]);
    in
    {
      devShells.${system}.default = pkgs.mkShell {
        buildInputs = [
          pkgs.influxdb2
          pythonEnv
        ];

        shellHook = ''
          export INFLUX_DIR="$PWD/influx_data"
          export PORT=8086
          
          mkdir -p "$INFLUX_DIR/engine" "$INFLUX_DIR/configs"

          echo "--------------------------------------------------------"
          echo " Доступные команды InfluxDB-стенда:"
          echo "   start-influx - Запустить локальный сервер InfluxDB"
          echo "   stop-influx  - Остановить сервер InfluxDB"
          echo "   run-bench    - Сгенерировать метрики и собрать .tsm файлы"
          echo "--------------------------------------------------------"

          # Запуск демона с указанием локальных путей хранения
          alias start-influx="influxd --bolt-path=\$INFLUX_DIR/influxd.bolt --engine-path=\$INFLUX_DIR/engine --http-bind-address=127.0.0.1:\$PORT > \$INFLUX_DIR/stdout.log 2>&1 & echo \$! > \$INFLUX_DIR/influxd.pid"
          alias stop-influx="kill \$(cat \$INFLUX_DIR/influxd.pid) && rm \$INFLUX_DIR/influxd.pid"
          alias run-bench="python collect_influx_blocks.py"
        '';
      };
    };
}
