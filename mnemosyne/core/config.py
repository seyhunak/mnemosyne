import os
import yaml

CONFIG_DIR = os.path.expanduser("~/.mnemosyne")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.yaml")


class Config:
    def __init__(self):
        self.data = {}

    def load(self):
        if not os.path.exists(CONFIG_PATH):
            return {}

        with open(CONFIG_PATH, "r") as f:
            self.data = yaml.safe_load(f) or {}

        return self.data

    def save(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)

        with open(CONFIG_PATH, "w") as f:
            yaml.dump(self.data, f)

    def set_vault(self, path: str):
        self.data["vault_path"] = path
        self.save()

    def get_vault(self):
        self.load()
        return self.data.get("vault_path")