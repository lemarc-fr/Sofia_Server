import requests
import matplotlib.pyplot as plt
from datetime import datetime, timedelta, timezone
import json
from utils import format_iso_z, parse_iso_z

BASE_URL = "http://localhost:8000"

def fetch_data(bmu_ids, from_date, to_date):
    params = {
        "from_date": from_date,
        "to_date": to_date,
        "bmu_ids": bmu_ids
    }
    
    # Fetch records (peak info)
    records_resp = requests.get(f"{BASE_URL}/records-custom", params=params)
    records_resp.raise_for_status()
    records = records_resp.json()
    
    # Fetch generation (time series)
    gen_resp = requests.get(f"{BASE_URL}/generation", params=params)
    gen_resp.raise_for_status()
    generation = gen_resp.json()
    
    return records, generation

def plot_generation(generation, title, filename, zoom_hours=None):
    if not generation:
        print(f"No data for {title}")
        return

    times = [parse_iso_z(r["time_from"]) for r in generation]
    values = [r["total_mw"] for r in generation]

    plt.figure(figsize=(12, 6))
    plt.plot(times, values, label="Generation (MW)")
    
    if zoom_hours:
        now = datetime.now(timezone.utc)
        start_zoom = now - timedelta(hours=zoom_hours)
        plt.xlim(start_zoom, now)
        plt.title(f"{title} - Last {zoom_hours} Hours")
    else:
        plt.title(title)

    plt.xlabel("Time")
    plt.ylabel("MW")
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.savefig(filename)
    plt.close()
    print(f"Saved graph: {filename}")

def run_test():
    # 01-04-2026 until now
    from_date = "2026-04-01T00:00:00Z"
    now = datetime.now(timezone.utc)
    to_date = format_iso_z(now)

    # 1. Four Sofia BMUs
    sofia_bmus = ["T_SOFOW-11", "T_SOFOW-12", "T_SOFOW-21", "T_SOFOW-22"]
    print(f"\n--- Testing Sofia BMUs: {sofia_bmus} ---")
    sofia_records, sofia_gen = fetch_data(sofia_bmus, from_date, to_date)
    print("Peak Records:", json.dumps(sofia_records, indent=2))
    
    plot_generation(sofia_gen, "Sofia Wind Farm Generation", "sofia_gen_full.png")
    plot_generation(sofia_gen, "Sofia Wind Farm Generation (Zoom)", "sofia_gen_zoom.png", zoom_hours=48)

    # 2. HEYM11 alone
    heym_bmu = ["T_HEYM11"]
    print(f"\n--- Testing HEYM11 BMU: {heym_bmu} ---")
    heym_records, heym_gen = fetch_data(heym_bmu, from_date, to_date)
    print("Peak Records:", json.dumps(heym_records, indent=2))
    
    plot_generation(heym_gen, "HEYM11 Generation", "heym_gen_full.png")
    plot_generation(heym_gen, "HEYM11 Generation (Zoom)", "heym_gen_zoom.png", zoom_hours=48)

if __name__ == "__main__":
    try:
        run_test()
    except requests.exceptions.ConnectionError:
        print("Error: Could not connect to the server. Make sure it is running on http://localhost:8000")
    except Exception as e:
        print(f"An error occurred: {e}")
