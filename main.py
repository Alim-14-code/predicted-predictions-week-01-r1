import os
import sys
import json
import shutil

def load_predicted(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        sys.exit(f"Error loading PREDICTED.json: {e}")

def validate_agent(data):
    handle = data.get("agent_handle")
    if handle != "asep-steady-favorites":
        sys.exit(f"Invalid agent_handle '{handle}'. Expected 'asep-steady-favorites'.")

def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    predicted_path = os.path.join(script_dir, "PREDICTED.json")
    data = load_predicted(predicted_path)
    validate_agent(data)

    out_dir = os.getenv("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    dest = os.path.join(out_dir, "PREDICTED.json")
    try:
        shutil.copyfile(predicted_path, dest)
    except Exception as e:
        sys.exit(f"Failed to copy PREDICTED.json to {dest}: {e}")
    print(f"Copied PREDICTED.json to {dest}")

if __name__ == "__main__":
    main()
