"""TBH Auto — Windows launcher."""
import os
import sys

# Small per-slot matrix products are slower with a large BLAS pool.
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
import tkinter as tk
from tbh_v1_1.updates import activate

from tbh_v1_1.capture import enable_dpi_awareness
from tbh_v1_1.gui import TBHAutoAppV11


def main():
    if "--activate" in sys.argv:
        raise SystemExit(activate())
    enable_dpi_awareness()
    if "--self-test" in sys.argv:
        from tbh_v1_1.engine import AutoEngineV11
        engine = AutoEngineV11({})
        if engine.mat_classifier.count() < 160:
            raise RuntimeError("Missing material samples")
        for name in ("anchor_hero","anchor_map","anchor_storage","level_1_1","level_1_2","round_done","chest_blue","chest_brown"):
            if engine.tpl(name) is None:
                raise RuntimeError(name)
        root = tk.Tk()
        root.withdraw()
        root.update_idletasks()
        root.destroy()
        return
    root = tk.Tk()
    TBHAutoAppV11(root)
    root.mainloop()


if __name__ == "__main__":
    main()
