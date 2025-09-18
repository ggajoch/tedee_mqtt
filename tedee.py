import requests
import time
from datetime import datetime
from typing import List, Dict, Any, Callable, Optional
from requests.exceptions import RequestException
import paho.mqtt.client as mqtt
from typing import List, Dict, Any
from datetime import datetime
import os

event_types = {
    62: ["Incorrect PIN entered", "incorrect_pin"],
    75: ["Unauthorised PIN entered", "unauthorized_pin"],
}

class TedeeEventMonitor:
    def __init__(self, device_id: int, api_token: str = "token123"):
        self.device_id = device_id
        self.api_token = api_token
        self.last_processed_timestamp = None
        self.running = False
        self.url = "https://api.tedee.com/api/v37/my/deviceactivity"
        self.headers = {
            "Authorization": f"PersonalKey {self.api_token}",
            "accept": "application/json",
        }

    def parse_timestamp(self, timestamp_str: str) -> datetime:
        """Parse API timestamp string to datetime object"""
        try:
            # Handle both with and without timezone info
            if timestamp_str.endswith("Z"):
                timestamp_str = timestamp_str[:-1] + "+00:00"
            return datetime.fromisoformat(timestamp_str)
        except ValueError:
            # Fallback parsing
            return datetime.fromisoformat(timestamp_str.replace("Z", ""))

    def fetch_device_activity(self, elements: int = 20) -> Optional[Dict[str, Any]]:
        """Fetch device activity from API"""
        params = {"deviceId": self.device_id, "elements": elements}

        try:
            response = requests.get(
                self.url, headers=self.headers, params=params, timeout=30
            )
            response.raise_for_status()
            return response.json()
        except RequestException as e:
            print(f"Error fetching data: {e}")
            return None

    def parse_events(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Return all events of a given type from API data"""
        if not data.get("success", False):
            return []
        result_entries = data.get("result", [])
        return result_entries

    def filter_event_type(self, entries: List[Dict[str, Any]], event_type: int) -> List[Dict[str, Any]]:
        return [entry for entry in entries if entry.get("event") == event_type]

    def filter_new_by_date(self, event_entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Return only events newer than last_processed_timestamp, and update timestamp"""
        if not event_entries:
            return []

        # If this is the first run, set baseline timestamp and skip processing
        if self.last_processed_timestamp is None:
            timestamps = [self.parse_timestamp(entry["date"]) for entry in event_entries]
            if timestamps:
                self.last_processed_timestamp = max(timestamps)
                print(f"First run - setting baseline timestamp to: {self.last_processed_timestamp}")
            return []

        new_entries = []
        latest_timestamp = self.last_processed_timestamp
        for entry in event_entries:
            entry_timestamp = self.parse_timestamp(entry["date"])
            if entry_timestamp > self.last_processed_timestamp:
                new_entries.append({
                    "id": entry.get("id"),
                    "date": entry.get("date"),
                    "timestamp": entry_timestamp,
                    "pinAlias": entry.get("pinAlias"),
                    "deviceId": entry.get("deviceId"),
                    "userId": entry.get("userId"),
                    "username": entry.get("username"),
                    "event": int(entry.get("event")),
                })
                if entry_timestamp > latest_timestamp:
                    latest_timestamp = entry_timestamp
        if latest_timestamp > self.last_processed_timestamp:
            self.last_processed_timestamp = latest_timestamp
            print(f"Updated last processed timestamp to: {self.last_processed_timestamp}")
        return new_entries

    def start_monitoring(
        self,
        callback: Callable[[List[Dict[str, Any]], int], None],
        interval: int = 10
    ):
        """Start monitoring loop for all event_types"""
        self.running = True
        print(
            f"Starting monitoring for device {self.device_id} every {interval} seconds..."
        )
        print("Press Ctrl+C to stop")

        try:
            while self.running:
                print(
                    f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Checking for new events..."
                )

                data = self.fetch_device_activity()
                if data:
                    new_events = self.filter_new_by_date(self.parse_events(data))
                    print(new_events)
                    for event_type in event_types:
                        filtered_events = self.filter_event_type(new_events, event_type)
                        if filtered_events:
                            print(f"Found {len(filtered_events)} new event type {event_type} entries")
                            callback(filtered_events, event_type)
                        else:
                            print(f"No new event type {event_type} entries found")

                time.sleep(interval)

        except KeyboardInterrupt:
            print("\nStopping monitor...")
            self.running = False

    def stop_monitoring(self):
        """Stop the monitoring loop"""
        self.running = False


# Environment variables
DEVICE_ID = int(os.getenv('TEDEE_DEVICE_ID'))
API_TOKEN = os.getenv('TEDEE_API_TOKEN')
MQTT_BROKER_HOST = os.getenv('MQTT_BROKER_HOST')
MQTT_BROKER_PORT = int(os.getenv('MQTT_BROKER_PORT'))
MQTT_USERNAME = os.getenv('MQTT_USERNAME')
MQTT_PASSWORD = os.getenv('MQTT_PASSWORD')
MQTT_TOPIC = os.getenv('MQTT_TOPIC')
MONITOR_INTERVAL = int(os.getenv('MONITOR_INTERVAL'))



def mqtt_pin_callback(
    new_events: List[Dict[str, Any]],
    event_type: int,
    broker_host: str = MQTT_BROKER_HOST,
    broker_port: int = MQTT_BROKER_PORT,
    username: str = MQTT_USERNAME,
    password: str = MQTT_PASSWORD,
    base_topic: str = MQTT_TOPIC,
) -> None:
    """
    Unified MQTT callback for pin alias events. Publishes to base_topic/event_types[event_type][1] if defined, else base_topic/event_type.
    """
    if not new_events:
        return

    topic_name = event_types.get(event_type, [None, str(event_type)])[1]
    topic = f"{base_topic}/{topic_name}"

    try:
        client = mqtt.Client(protocol=mqtt.MQTTv311)
        client.username_pw_set(username, password)
        client.connect(broker_host, broker_port)

        for event in new_events:
            print(event)
            pin_alias = event.get("pinAlias")
            if pin_alias:
                message = pin_alias
            else:
                message = "_"
            result = client.publish(topic, message)
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                print(f"✅ MQTT: Published '{pin_alias}' to {topic}")
            else:
                print(f"❌ MQTT: Failed to publish '{pin_alias}' (error: {result.rc})")
        client.disconnect()
    except Exception as e:
        print(f"❌ MQTT Error ({event_type}): {e}")


if __name__ == "__main__":
    print("=== Tedee MQTT ===")
    # Create monitor
    monitor = TedeeEventMonitor(device_id=DEVICE_ID, api_token=API_TOKEN)

    # Start monitoring for all event_types using unified callback
    monitor.start_monitoring(
        callback=lambda events, event_type: mqtt_pin_callback(events, event_type, base_topic=MQTT_TOPIC),
        interval=MONITOR_INTERVAL
    )
