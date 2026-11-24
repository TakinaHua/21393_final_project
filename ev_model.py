"""Shared constant-power Model 3 parameters."""
import hashlib
import json
from pathlib import Path


def load_model_config(path=None):
    path = Path(path) if path else Path(__file__).with_name("model_config.json")
    config = json.loads(path.read_text())
    config["config_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return config


def vehicle_parameters(config):
    vehicle, trip = config["vehicle"], config["trip"]
    return {
        "name": vehicle["name"],
        "reference_year": vehicle["reference_year"],
        "battery_kwh": vehicle["battery_kwh"],
        "peak_kw": vehicle["peak_kw"],
        "consumption_kwh_per_km": vehicle["average_energy_kwh_per_100_miles"] / (100 * vehicle["km_per_mile"]),
        "initial_kwh": vehicle["battery_kwh"] * trip["initial_soc"],
        "reserve_fraction": trip["reserve_fraction"],
    }
