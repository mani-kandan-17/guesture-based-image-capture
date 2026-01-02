import os
from datetime import datetime
from picamera2 import Picamera2
import smbus
from time import sleep
from apds9960 import APDS9960
from apds9960.const import *
from supabase import create_client, Client
import cv2
import numpy as np


# ---------------------------------------------------------------------------------------
# SUPABASE CONFIG
# ---------------------------------------------------------------------------------------
SUPABASE_URL = "https://acaqniyistqbmbsgrjkn.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFjYXFuaXlpc3RxYm1ic2dyamtuIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NjI1ODc5NjAsImV4cCI6MjA3ODE2Mzk2MH0.RKFj7FpG-Vy6K_Sg27D3f6QYai1QIkNI0fDpjBeblMw"
BUCKET_NAME = "captured_images"

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


# ---------------------------------------------------------------------------------------
# GESTURE SENSOR INITIALIZATION (optimized)
# ---------------------------------------------------------------------------------------
bus = smbus.SMBus(1)
apds = APDS9960(bus)

# Enable gesture sensor FIRST (recommended)
apds.enableGestureSensor()
sleep(0.3)

# Set gesture settings
apds.setGestureGain(3)
apds.setGestureLEDDrive(3)
apds.setGestureWaitTime(2)

GESTURE_MAP = {
    APDS9960_DIR_UP: "DOWN",
    APDS9960_DIR_DOWN: "UP",
    APDS9960_DIR_LEFT: "RIGHT",
    APDS9960_DIR_RIGHT: "LEFT",
    APDS9960_DIR_NEAR: "NEAR",
    APDS9960_DIR_FAR: "FAR"
}

print("[Gesture] APDS9960 initialized and ready.")


def list_supabase_images():
    
    files = supabase.storage.from_(BUCKET_NAME).list()
    if not files:
        print("[URLs] No files found.")
        return
    
    print(f"[URLs] Found {len(files)} files:")
    for f in files:
        url = supabase.storage.from_(BUCKET_NAME).get_public_url(f["name"])
        print(url)
        
        
def read_gesture():
    """Non-blocking gesture reader."""
    if apds.isGestureAvailable():
        gesture = apds.readGesture()
        return GESTURE_MAP.get(gesture, "UNKNOWN")
    return None


# ---------------------------------------------------------------------------------------
# SUPABASE UPLOAD FUNCTION
# ---------------------------------------------------------------------------------------
def upload_to_supabase(image_path, remote_name):
    try:
        with open(image_path, "rb") as f:
            supabase.storage.from_(BUCKET_NAME).upload(remote_name, f, {"upsert": "true"})
        print(f"[Supabase] Uploaded as: {remote_name}")
        return True
    except Exception as e:
        print(f"[Supabase] ERROR: {e}")
        return False


# ---------------------------------------------------------------------------------------
# CAMERA SETUP (optimized for BGR output)
# ---------------------------------------------------------------------------------------
save_dir = "/home/pi/captured_images"
os.makedirs(save_dir, exist_ok=True)

picam2 = Picamera2()

# Force camera to output BGR directly → no conversion needed
config = picam2.create_preview_configuration(main={"format": "BGR888"})
picam2.configure(config)
picam2.start()

print("\n[Camera] Live preview ON. Waiting for gestures...\n")


# ---------------------------------------------------------------------------------------
# FILTER FUNCTIONS
# ---------------------------------------------------------------------------------------
def apply_none(frame):
    return frame  # No processing


def apply_gray(frame):
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)


def apply_cartoon(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blur = cv2.medianBlur(gray, 7)
    edges = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 9, 9
    )
    color = cv2.bilateralFilter(frame, 9, 150, 150)
    return cv2.bitwise_and(color, color, mask=edges)


def apply_blur(frame):
    return cv2.GaussianBlur(frame, (15, 15), 0)


filters = [apply_none, apply_gray, apply_cartoon, apply_blur]
filter_names = ["NONE", "GRAY", "CARTOON", "BLUR"]
current_filter = 0


# ---------------------------------------------------------------------------------------
# MAIN LOOP
# ---------------------------------------------------------------------------------------
try:
    while True:
        frame = picam2.capture_array()

        # NONE filter = raw frame (no copy)
        if current_filter == 0:
            filtered_frame = frame
        else:
            filtered_frame = filters[current_filter](frame.copy())

        # Show preview
        cv2.imshow("Live Preview", filtered_frame)
        cv2.waitKey(1)

        # Read gesture
        gesture = read_gesture()

        if gesture:
            print(f"[Gesture] {gesture}")

            # Switch filter
            if gesture == "LEFT":
                current_filter = (current_filter + 1) % len(filters)
                print(f"[Filter] → {filter_names[current_filter]}")
                sleep(0.4)
                continue

            # Capture and upload
            if gesture == "UP":
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"capture_{timestamp}.jpg"
                local_path = os.path.join(save_dir, filename)

                cv2.imwrite(local_path, filtered_frame)
                print(f"[Camera] Saved: {local_path}")

                if upload_to_supabase(local_path, filename):
                    os.remove(local_path)
                    print("[Local] Deleted after upload")

                sleep(0.6)

            # List images
            if gesture == "RIGHT":
                list_supabase_images()
                sleep(0.3)

except KeyboardInterrupt:
    print("\n[System] Stopped by user.\n")

finally:
    cv2.destroyAllWindows()
    picam2.stop()
    print("[Camera] Preview stopped.")
