import RPi.GPIO as GPIO
import requests
import time
from datetime import datetime

# ══════════════════════════════════════════════
#  CONFIGURATION — edit these before running
# ══════════════════════════════════════════════
API_KEY        = "XTI7DBT027AIXHCP"   # From ThingSpeak channel
THINGSPEAK_URL = "https://api.thingspeak.com/update"

# ── Pin Numbers (BCM) ─────────────────────────
IR_PIN   = 17   # Pin 11 → IR OUT
TRIG_PIN = 23   # Pin 16 → HC-SR04 TRIG
ECHO_PIN = 24   # Pin 18 → HC-SR04 ECHO

# ── Timing Settings ───────────────────────────
UPLOAD_EVERY      = 15   # seconds between ThingSpeak uploads
WINDOW_PERIOD     = 60   # seconds per density window
DENSITY_THRESHOLD = 10   # vehicles/min to flag congestion

# ══════════════════════════════════════════════
#  GPIO SETUP
# ══════════════════════════════════════════════
GPIO.setmode(GPIO.BCM)
GPIO.setup(IR_PIN,   GPIO.IN)
GPIO.setup(TRIG_PIN, GPIO.OUT)
GPIO.setup(ECHO_PIN, GPIO.IN)
GPIO.output(TRIG_PIN, False)
time.sleep(0.5)  # let sensors settle

# ══════════════════════════════════════════════
#  STATE VARIABLES
# ══════════════════════════════════════════════
vehicle_count  = 0
density        = 0
congestion     = 0
last_ir_state  = GPIO.HIGH
last_upload    = time.time()
window_start   = time.time()

# ══════════════════════════════════════════════
#  FUNCTIONS
# ══════════════════════════════════════════════

def get_distance():
    """
    Trigger HC-SR04 and return distance in cm.
    Returns -1 if reading times out.
    """
    # Send 10us pulse to TRIG
    GPIO.output(TRIG_PIN, True)
    time.sleep(0.00001)
    GPIO.output(TRIG_PIN, False)

    # Wait for ECHO to go HIGH
    timeout_start = time.time()
    while GPIO.input(ECHO_PIN) == 0:
        if time.time() - timeout_start > 0.05:
            return -1  # timeout

    pulse_start = time.time()

    # Wait for ECHO to go LOW
    while GPIO.input(ECHO_PIN) == 1:
        if time.time() - pulse_start > 0.05:
            return -1  # timeout

    pulse_end = time.time()

    # Distance = time × speed of sound / 2
    duration = pulse_end - pulse_start
    distance = duration * 17150  # cm
    return round(distance, 1)


def detect_vehicle_ultrasonic(distance, threshold_cm=50):
    """
    Returns True if an object is within threshold_cm.
    Adjust threshold based on your lane width.
    """
    if distance == -1:
        return False
    return distance < threshold_cm


def upload_to_thingspeak(count, dens, cong, distance):
    """Send all fields to ThingSpeak."""
    try:
        params = {
            "api_key": API_KEY,
            "field1":  count,       # Vehicle count (this window)
            "field2":  dens,        # Density (vehicles/min)
            "field3":  cong,        # Congestion flag (0 or 1)
            "field4":  distance     # Latest ultrasonic distance (cm)
        }
        response = requests.get(THINGSPEAK_URL, params=params, timeout=10)
        if response.status_code == 200:
            print(f"  [ThingSpeak ✓] Count:{count}  Density:{dens}  Congestion:{cong}  Distance:{distance}cm")
        else:
            print(f"  [ThingSpeak ✗] HTTP {response.status_code}")
    except Exception as e:
        print(f"  [ThingSpeak ✗] Error: {e}")


def print_status():
    """Clean terminal display."""
    status = "🔴 CONGESTED" if congestion else "🟢 Clear"
    print(f"\n{'═'*50}")
    print(f"  Time     : {datetime.now().strftime('%H:%M:%S')}")
    print(f"  Count    : {vehicle_count}  (this window)")
    print(f"  Density  : {density} vehicles/min")
    print(f"  Status   : {status}")
    print(f"{'═'*50}")


# ══════════════════════════════════════════════
#  MAIN LOOP
# ══════════════════════════════════════════════
print("╔══════════════════════════════════════╗")
print("║     Traffic Monitor — Starting       ║")
print("╠══════════════════════════════════════╣")
print(f"║  IR Sensor  → GPIO {IR_PIN} (Pin 11)        ║")
print(f"║  US TRIG    → GPIO {TRIG_PIN} (Pin 16)        ║")
print(f"║  US ECHO    → GPIO {ECHO_PIN} (Pin 18)        ║")
print(f"║  Threshold  → {DENSITY_THRESHOLD} vehicles/min         ║")
print("╚══════════════════════════════════════╝\n")

try:
    while True:
        now = time.time()

        # ── Read IR Sensor ─────────────────────────────
        current_ir = GPIO.input(IR_PIN)

        # Falling edge = vehicle breaks the IR beam
        if last_ir_state == GPIO.HIGH and current_ir == GPIO.LOW:
            vehicle_count += 1
            print(f"  🚗 [IR]  Vehicle detected!  Count this window: {vehicle_count}")
            time.sleep(0.3)  # debounce

        last_ir_state = current_ir

        # ── Read Ultrasonic Sensor ──────────────────────
        distance = get_distance()

        if detect_vehicle_ultrasonic(distance, threshold_cm=50):
            print(f"  📡 [US]  Object at {distance} cm — vehicle present")

        # ── Density Window Reset (every 60 seconds) ─────
        if now - window_start >= WINDOW_PERIOD:
            density       = vehicle_count
            congestion    = 1 if density >= DENSITY_THRESHOLD else 0
            vehicle_count = 0
            window_start  = now
            print_status()

        # ── ThingSpeak Upload (every 15 seconds) ─────────
        if now - last_upload >= UPLOAD_EVERY:
            upload_to_thingspeak(vehicle_count, density, congestion, distance)
            last_upload = now

        time.sleep(0.1)  # loop delay

except KeyboardInterrupt:
    print("\n\nMonitor stopped by user (Ctrl+C)")

finally:
    GPIO.cleanup()