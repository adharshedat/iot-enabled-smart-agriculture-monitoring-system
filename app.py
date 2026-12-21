import json
import math
import random
import threading
import time
from collections import deque
from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template_string
import paho.mqtt.client as mqtt

APP_NAME = "Android Smart Agriculture Simulator"
BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
SENSOR_TOPIC = "smartfarm/android/sensors"
CONTROL_TOPIC = "smartfarm/android/control"
STATUS_TOPIC = "smartfarm/android/status"
PUBLISH_INTERVAL = 5

app = Flask(__name__)
lock = threading.RLock()

state = {
    "temperature": 28.0,
    "humidity": 65.0,
    "soil_moisture": 56.0,
    "light_intensity": 550,
    "rain_detected": False,
    "pump": False,
    "fan": False,
    "grow_light": False,
    "mode": "AUTO",
    "mqtt_connected": False,
    "last_update": None,
    "last_reason": "Waiting for first sensor reading",
    "uptime_started": time.time(),
}
history = deque(maxlen=120)
mqtt_client = None
stop_event = threading.Event()
sim_thread_started = False
start_lock = threading.Lock()
def timestamp():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")



def on_connect(client, userdata, flags, reason_code, properties):
    connected = not reason_code.is_failure
    with lock:
        state["mqtt_connected"] = connected
    if connected:
        client.subscribe(CONTROL_TOPIC)
        client.publish(STATUS_TOPIC, json.dumps({
            "device": "android-virtual-farm",
            "status": "online",
            "timestamp": timestamp()
        }), qos=0)



def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    with lock:
        state["mqtt_connected"] = False


def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        with lock:
            for key in ("pump", "fan", "grow_light"):
                if key in payload:
                    state[key] = bool(payload[key])
            if payload.get("reason"):
                state["last_reason"] = str(payload["reason"])
    except (ValueError, UnicodeDecodeError):
        pass


def publish_control(reason):
    with lock:
        payload = {
            "pump": state["pump"],
            "fan": state["fan"],
            "grow_light": state["grow_light"],
            "mode": state["mode"],
            "reason": reason,
            "timestamp": timestamp(),
        }
    if mqtt_client is not None:
        try:
            mqtt_client.publish(CONTROL_TOPIC, json.dumps(payload), qos=0)
        except Exception:
            pass


def apply_automation():
    with lock:
        if state["mode"] != "AUTO":
            return
        old = (state["pump"], state["fan"], state["grow_light"])
        soil = state["soil_moisture"]
        temp = state["temperature"]
        light = state["light_intensity"]

        # Hysteresis prevents rapid relay switching.
        if soil < 30:
            state["pump"] = True
        elif soil >= 45:
            state["pump"] = False

        if temp > 32:
            state["fan"] = True
        elif temp <= 29:
            state["fan"] = False

        if light < 300:
            state["grow_light"] = True
        elif light > 420:
            state["grow_light"] = False

        new = (state["pump"], state["fan"], state["grow_light"])
        changed = new != old
        reason = (
            f"Automatic rules: soil {soil:.1f}%, "
            f"temperature {temp:.1f}°C, light {light} lux"
        )
        if changed:
            state["last_reason"] = reason

    if changed:
        publish_control(reason)


def simulator_loop():
    tick = 0
    soil = 56.0
    while not stop_event.is_set():
        tick += 1
        phase = (tick % 180) / 180.0 * 2.0 * math.pi
        temp = 28.0 + 4.8 * math.sin(phase - 0.8) + random.uniform(-0.6, 0.6)
        humidity = 64.0 - (temp - 28.0) * 1.5 + random.uniform(-2.0, 2.0)
        light = int(max(40, min(1000, 520 + 430 * math.sin(phase - 1.2) + random.uniform(-35, 35))))
        rain = random.random() < 0.025

        with lock:
            pump_on = state["pump"]

        # Virtual soil dynamics: it dries naturally, while irrigation/rain increases moisture.
        soil -= random.uniform(0.15, 0.42)
        if pump_on:
            soil += random.uniform(1.5, 2.4)
        if rain:
            soil += random.uniform(2.0, 4.0)
        soil = max(8.0, min(95.0, soil))

        with lock:
            state["temperature"] = round(max(18.0, min(42.0, temp)), 1)
            state["humidity"] = round(max(25.0, min(95.0, humidity)), 1)
            state["soil_moisture"] = round(soil, 1)
            state["light_intensity"] = light
            state["rain_detected"] = rain
            state["last_update"] = timestamp()
            sample = {
                "timestamp": state["last_update"],
                "temperature": state["temperature"],
                "humidity": state["humidity"],
                "soil_moisture": state["soil_moisture"],
                "light_intensity": state["light_intensity"],
                "rain_detected": state["rain_detected"],
                "pump": state["pump"],
                "fan": state["fan"],
                "grow_light": state["grow_light"],
            }
            history.append(sample)

        apply_automation()

        # Publish sensor telemetry after evaluating the rules.
        with lock:
            payload = {
                "device_id": "android-virtual-farm",
                "timestamp": state["last_update"],
                "temperature": state["temperature"],
                "humidity": state["humidity"],
                "soil_moisture": state["soil_moisture"],
                "light_intensity": state["light_intensity"],
                "rain_detected": state["rain_detected"],
            }
        if mqtt_client is not None:
            try:
                mqtt_client.publish(SENSOR_TOPIC, json.dumps(payload), qos=0)
            except Exception:
                pass

        stop_event.wait(PUBLISH_INTERVAL)


def start_services():
    global mqtt_client, sim_thread_started
    with start_lock:
        if sim_thread_started:
            return
        mqtt_client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="android-virtual-smart-farm"
        )
        mqtt_client.on_connect = on_connect
        mqtt_client.on_disconnect = on_disconnect
        mqtt_client.on_message = on_message
        mqtt_client.reconnect_delay_set(min_delay=1, max_delay=30)
        try:
            mqtt_client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
            mqtt_client.loop_start()
        except Exception as exc:
            with lock:
                state["last_reason"] = (
                    "MQTT broker not connected. Start Mosquitto, then restart app. "
                    f"Details: {exc}"
                )
        thread = threading.Thread(target=simulator_loop, daemon=True)
        thread.start()
        sim_thread_started = True


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Agriculture Monitor</title>
<style>
:root{font-family:system-ui,-apple-system,Segoe UI,sans-serif;color:#eaf2ef;background:#101a18}
*{box-sizing:border-box}body{margin:0;padding:18px;max-width:900px;margin:auto}
header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:1.45rem;margin:4px 0}p{color:#a9bbb4;margin:4px 0 18px}
.pill{border:1px solid #38534a;border-radius:20px;padding:6px 10px;font-size:.8rem}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.card{background:#1b2a25;border:1px solid #2b4038;border-radius:16px;padding:15px}
.metric{font-size:1.8rem;font-weight:700;margin-top:5px}
.small{font-size:.8rem;color:#a9bbb4}.bar{height:8px;background:#33453e;border-radius:9px;margin-top:10px;overflow:hidden}
.fill{height:100%;background:#65c99a;border-radius:9px;width:0}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
button{border:0;border-radius:10px;padding:10px 13px;background:#315d4a;color:white;font-weight:650}
button.secondary{background:#34433e}button:active{opacity:.75}
.relay{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid #30433b}
.on{color:#73dda5;font-weight:700}.off{color:#e5a49a;font-weight:700}
canvas{width:100%;height:150px;background:#14211c;border-radius:10px;margin-top:10px}
.footer{font-size:.78rem;color:#91a69d;margin:18px 2px}
@media(min-width:650px){.grid{grid-template-columns:repeat(4,minmax(0,1fr))}.wide{grid-column:span 2}}
</style>
</head>
<body>
<header><div><h1>🌱 Smart Agriculture Monitor</h1><div class="small">Android-only virtual IoT farm</div></div><span class="pill" id="mqtt">MQTT: connecting…</span></header>
<p>Simulated sensor readings update every 5 seconds.</p>
<section class="grid">
 <div class="card"><div class="small">Soil moisture</div><div class="metric" id="soil">--%</div><div class="bar"><div class="fill" id="soilbar"></div></div></div>
 <div class="card"><div class="small">Temperature</div><div class="metric" id="temp">--°C</div><div class="small">Ambient temperature</div></div>
 <div class="card"><div class="small">Humidity</div><div class="metric" id="humidity">--%</div><div class="small">Relative humidity</div></div>
 <div class="card"><div class="small">Light intensity</div><div class="metric" id="light">-- lux</div><div class="small">Simulated light level</div></div>
 <div class="card wide"><b>Virtual actuator status</b>
  <div class="relay"><span>Water pump</span><span id="pump" class="off">OFF</span></div>
  <div class="relay"><span>Cooling fan</span><span id="fan" class="off">OFF</span></div>
  <div class="relay"><span>Grow light</span><span id="grow_light" class="off">OFF</span></div>
  <div class="controls"><button onclick="setMode('AUTO')">Automatic mode</button><button class="secondary" onclick="setMode('MANUAL')">Manual mode</button></div>
  <div class="small" id="mode" style="margin-top:8px">Mode: --</div>
 </div>
 <div class="card wide"><b>Manual actuator controls</b><div class="small">Switch to MANUAL mode to use these buttons.</div>
  <div class="controls">
   <button class="secondary" onclick="toggleRelay('pump')">Pump</button>
   <button class="secondary" onclick="toggleRelay('fan')">Fan</button>
   <button class="secondary" onclick="toggleRelay('grow_light')">Grow light</button>
  </div>
 </div>
 <div class="card wide"><b>Recent soil moisture trend</b><canvas id="chart" width="600" height="150"></canvas></div>
 <div class="card wide"><b>System information</b><div class="small" id="updated">Waiting for data…</div><div class="small" id="reason" style="margin-top:7px"></div><div class="small" id="rain" style="margin-top:7px"></div></div>
</section>
<div class="footer">Simulation only — no physical sensors, pump, fan, or grow light are connected. Keep this page and the Termux service running.</div>
<script>
let latest=null;
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});return r.json();}
function relay(id,on){const el=document.getElementById(id);el.textContent=on?'ON':'OFF';el.className=on?'on':'off';}
function draw(samples){
 const c=document.getElementById('chart'),ctx=c.getContext('2d'),w=c.width,h=c.height;
 ctx.clearRect(0,0,w,h);ctx.strokeStyle='#385047';ctx.lineWidth=1;
 for(let i=0;i<4;i++){let y=12+i*(h-24)/3;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
 if(samples.length<2)return;
 ctx.strokeStyle='#73dda5';ctx.lineWidth=3;ctx.beginPath();
 samples.forEach((s,i)=>{let x=i/(samples.length-1)*w,y=h-12-(s.soil_moisture/100)*(h-24);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();
}
async function refresh(){
 try{
  const d=await api('/api/status');latest=d;
  document.getElementById('soil').textContent=d.soil_moisture+'%';
  document.getElementById('soilbar').style.width=d.soil_moisture+'%';
  document.getElementById('temp').textContent=d.temperature+'°C';
  document.getElementById('humidity').textContent=d.humidity+'%';
  document.getElementById('light').textContent=d.light_intensity+' lux';
  relay('pump',d.pump);relay('fan',d.fan);relay('grow_light',d.grow_light);
  document.getElementById('mode').textContent='Mode: '+d.mode;
  document.getElementById('mqtt').textContent='MQTT: '+(d.mqtt_connected?'connected':'offline');
  document.getElementById('updated').textContent='Last update: '+(d.last_update||'waiting');
  document.getElementById('reason').textContent='Controller: '+d.last_reason;
  document.getElementById('rain').textContent='Simulated rain event: '+(d.rain_detected?'Yes':'No');
  draw(d.history);
 }catch(e){document.getElementById('mqtt').textContent='Dashboard connection error';}
}
async function setMode(mode){await api('/api/mode',{mode});refresh();}
async function toggleRelay(relayName){
 if(!latest||latest.mode!=='MANUAL'){alert('Select Manual mode first.');return;}
 await api('/api/relay',{relay:relayName,on:!latest[relayName]});refresh();
}
refresh();setInterval(refresh,2000);
</script>
</body></html>"""


@app.route("/")
def index():
    return render_template_string(PAGE)


@app.route("/api/status")
def api_status():
    with lock:
        result = {k: v for k, v in state.items() if k != "uptime_started"}
        result["history"] = list(history)
    return jsonify(result)


@app.route("/api/mode", methods=["POST"])
def api_mode():
    data = request.get_json(silent=True) or {}
    mode = str(data.get("mode", "")).upper()
    if mode not in ("AUTO", "MANUAL"):
        return jsonify({"error": "mode must be AUTO or MANUAL"}), 400
    with lock:
        state["mode"] = mode
        reason = "Automatic control enabled" if mode == "AUTO" else "Manual control enabled"
        state["last_reason"] = reason
    if mode == "AUTO":
        apply_automation()
    publish_control(reason)
    return jsonify({"ok": True, "mode": mode})


@app.route("/api/relay", methods=["POST"])
def api_relay():
    data = request.get_json(silent=True) or {}
    relay = data.get("relay")
    if relay not in ("pump", "fan", "grow_light") or "on" not in data:
        return jsonify({"error": "invalid relay command"}), 400
    with lock:
        if state["mode"] != "MANUAL":
            return jsonify({"error": "switch to MANUAL mode first"}), 409
        state[relay] = bool(data["on"])
        reason = f"Manual command: {relay} {'ON' if state[relay] else 'OFF'}"
        state["last_reason"] = reason
    publish_control(reason)
    return jsonify({"ok": True, "relay": relay, "on": bool(data["on"])})


@app.route("/api/reset", methods=["POST"])
def api_reset():
    with lock:
        state.update({
            "soil_moisture": 56.0, "pump": False, "fan": False,
            "grow_light": False, "mode": "AUTO",
            "last_reason": "Simulation reset"
        })
        history.clear()
    publish_control("Simulation reset")
    return jsonify({"ok": True})


if __name__ == "__main__":
    start_services()
    print("\\nSmart Agriculture dashboard: http://127.0.0.1:5000")
    print("MQTT sensor topic:", SENSOR_TOPIC)
    print("MQTT control topic:", CONTROL_TOPIC)
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
0

0

