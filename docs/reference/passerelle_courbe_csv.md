# Passerelle avec courbe et CSV

Script : `sismo_serial_mqtt_plot_csv_19_11_26.py`

::: sismo_serial_mqtt_plot_csv_19_11_26
    options:
      show_root_heading: false
      show_root_toc_entry: false
      members: false

La lecture du port série et l'échange MQTT fonctionnent comme dans la
[passerelle légère](passerelle.md). Cette page présente ce qui est propre à
cette version : la courbe et l'enregistrement CSV.

::: sismo_serial_mqtt_plot_csv_19_11_26.SerialMqttPlotBridge
    options:
      members:
        - _record_sample
        - _update_baseline
        - _auto_ylim
        - _run_plot

::: sismo_serial_mqtt_plot_csv_19_11_26.CsvRecorder
    options:
      members: false

::: sismo_serial_mqtt_plot_csv_19_11_26.session_csv_path
