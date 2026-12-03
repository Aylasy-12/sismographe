import paho.mqtt.publish as publish
import paho.mqtt.client as mqtt
import ssl
import base64
import random, string
import math
import json
import time
import sys
import serial
import threading
import getpass
from queue import Queue # queue pour partager les données entre 2 thread
import matplotlib.pyplot as plt

# Initialisation de la liste pour stocker les données
data = []
Amp = 50
Offset = 32400
Amax = 60000
temps = [] #temps
data = [] # données

baudRate = 9600
portSerie = "com25"
# === Serial Port Configuration ===


# === MQTT Configuration ===
urlMqtt = "wss.webprofs.fr"
portMqtt = 443
protocol = "websockets"  # WebSocket Secure
mqtt_topic = "FABLAB_21_22/irem/sismo"  # Replace "your_name" with your actual name

#transport='websockets'    transport="tcp" pour ssl)
Username = "fablab2122"  
pwd = "2122"
auth = {
    'username':Username,
    'password':pwd
}

#initialisation du port série
ser = serial.Serial()
ser.port = portSerie # le port de l'Arduino
ser.baudrate = baudRate
ser.timeout = 1 # attente pour lecture du port série avec readline()
ser.open() # ouverture du port
time.sleep(1)# temporisation nécessaire le temps que le port soit ouvert

# Creation du la figure pour les graphes
fig = plt.figure(num=1, figsize=(10, 6), dpi=120, facecolor='w', edgecolor='k')# configuration du graphe 
ax = fig.add_subplot(1, 1, 1)


if ser.is_open==True:
    print("\n Le port série \"",ser.port,"\" est ouvert !\n")
    print("Vitesse de communication : ",baudRate," bauds\n")
    #print(ser, "\n") # affiche la configuration du port série 

def serialEvent():
    while True:
        try:
            data = ser.readline().decode('utf-8').strip('\r\n')
            if ((client.connected_flag) and (data != "")):
                print("envoi : "+mqtt_topic +"/out/ "+data)
                client.publish(mqtt_topic+"/out/",payload=data,qos=0)
            #time.sleep(0.21)
        except serial.SerialTimeoutException:
            print('-- SerialTimeoutException in serialEvent --- ', data)
            #break
        except:
            #pass
            print("erreur envoi données !!!")
            if (client.connected_flag == False):
                print("pb de connexion MQTT !!")

# fonction qui retourne une chaine aléatoire
def randomword(length):
    lettresEtChiffres = string.ascii_letters + string.digits
    chaineAleatoire = ''.join((random.choice(lettresEtChiffres) for i in range(length)))
    return chaineAleatoire

tls = {
  #'ca_certs':"",
  'tls_version':ssl.PROTOCOL_TLSv1_2
}

# The callback for when the client receives a CONNACK response from the server.
def on_connect(client, userdata, flags, rc):
  #print("Connected with result code "+str(rc))
  if (rc ==0):
      client.connected_flag=True #set flag
      print("connexion MQTT effectuée.\n")
      client.subscribe(mqtt_topic+"/in/")
      # à faire envoyer un signal à mqtt : client.publish(salle+"/"+KEY+"/out/",payload="{/"pymqttusb/":/"connexion établie/"}",qos=0)
  else :
      print("Problème de connexion, code : "+str(rc))
      client.connected_flag=False #set flag
  #print("flags "+str(flags))

# The callback for when a PUBLISH message is received from the server.
def on_message(client, userdata, msg):
    data = str(msg.payload.decode("utf-8"))
    print("réception : "+mqtt_topic+"/in/ "+data)
    ser.write((data+"\n").encode())
    print(data.encode())
    #ser.write("{\"led1\":\"B\"}\n".encode())

#def on_disconnect(client, userdata, rc):
#    print("disconnecting reason  "  +str(rc))
#    client.connected_flag=False
    #client.disconnect_flag=True

client = mqtt.Client(
    #mqtt.CallbackAPIVersion.VERSION1,
    client_id= randomword(8),
    clean_session=True,
    protocol=mqtt.MQTTv311,
    transport=protocol)    # transport="tcp" pour ssl transport='websockets' pour wss 
client.connected_flag=False
client.username_pw_set(username=auth["username"],password=auth["password"])
client.tls_set(tls_version=tls["tls_version"])
client.on_connect = on_connect
client.on_message = on_message
#client.reconnect_delay_set(min_delay=3, max_delay=120) # reconnection après 3 s puis si échec après 6 s jusqu'à 120 s
client.reconnect_delay_set(min_delay=1, max_delay=3600) # modif si coupure internet....
client.connect(urlMqtt, portMqtt, 60)

t = threading.Thread(target=serialEvent)# lecture du port serie dans un thread
t.start()

client.loop_forever()
