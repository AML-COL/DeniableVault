import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from ui.app import DeniableVaultApp

if __name__ == "__main__":
    app = DeniableVaultApp()
    app.mainloop()
