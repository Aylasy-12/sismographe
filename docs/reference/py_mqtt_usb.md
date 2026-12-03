# Passerelle configurée par JSON

Script : `py_mqtt_usb.py`

::: py_mqtt_usb
    options:
      show_root_heading: false
      show_root_toc_entry: false
      members: false

La lecture du port série et l'échange MQTT fonctionnent comme dans la
[passerelle légère](passerelle.md). Cette version se distingue par sa
configuration, lue dans un fichier JSON.

::: py_mqtt_usb.load_mqtt_config

::: py_mqtt_usb.UsbMqttBridge
    options:
      members: false
