"""Mineral saturation indices of water samples (calcite, dolomite, gypsum, fluorite) and CO2 pressure.

A compact aqueous model for ordinary groundwater: the major ions, fluoride and their main ion pairs,
with Truesdell-Jones activity coefficients (Davies where no parameters exist). The thermodynamic
constants are those used by WATEQ and PHREEQC (Truesdell and Jones 1974; Plummer and Busenberg 1982;
Parkhurst and Appelo 2013). ``tests/test_chemistry.py`` checks it against the seawater example in the
PHREEQC 3 manual. It is not a replacement for PHREEQC: there are no trace metals, redox or reactions.

SI = log10(ion activity product / solubility constant). Above 0 the mineral tends to precipitate,
below 0 it tends to dissolve; within about 0.3 of zero the water is near equilibrium.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MOLAR = {"ca": 40.078, "mg": 24.305, "na": 22.990, "k": 39.098, "cl": 35.453, "so4": 96.06,
         "hco3": 61.017, "co3": 60.009, "no3": 62.004, "f": 18.998}
CHARGE = {"ca": 2, "mg": 2, "na": 1, "k": 1, "cl": -1, "so4": -2, "hco3": -1, "co3": -2, "no3": -1, "f": -1,
          "h": 1, "oh": -1}
# Truesdell-Jones ion size (angstrom) and b
TJ = {"ca": (5.0, 0.165), "mg": (5.5, 0.20), "na": (4.08, 0.082), "k": (3.5, 0.015), "cl": (3.63, 0.017),
      "so4": (5.0, -0.04), "hco3": (5.4, 0.0), "co3": (5.4, 0.0), "h": (9.0, 0.0), "oh": (3.5, 0.0),
      "f": (3.5, 0.0), "no3": (3.0, 0.0),
      "cahco3": (6.0, 0.0), "mghco3": (4.0, 0.0), "naco3": (5.4, 0.0), "naso4": (5.4, 0.0), "kso4": (5.4, 0.0)}
# Ion pairs: (cation, anion, charge, log K at 25 C, enthalpy kcal/mol)
PAIRS = {
    "cahco3": ("ca", "hco3", 1, 1.106, 2.69), "caco3": ("ca", "co3", 0, 3.224, 3.545),
    "caso4": ("ca", "so4", 0, 2.25, 1.325), "caf": ("ca", "f", 1, 0.94, 4.12),
    "mghco3": ("mg", "hco3", 1, 1.07, 0.79), "mgco3": ("mg", "co3", 0, 2.98, 2.713),
    "mgso4": ("mg", "so4", 0, 2.37, 4.55), "mgf": ("mg", "f", 1, 1.82, 3.20),
    "nahco3": ("na", "hco3", 0, 0.40, 0.0), "naco3": ("na", "co3", -1, 1.27, 8.91),
    "naso4": ("na", "so4", -1, 0.70, 1.12), "naf": ("na", "f", 0, -0.24, 0.0),
    "kso4": ("k", "so4", -1, 0.85, 2.25), "hso4": ("h", "so4", -1, 1.988, 3.85),
    "hf": ("h", "f", 0, 3.18, 3.18),
}
MINERALS = {"si_calcite": "Calcite", "si_dolomite": "Dolomite", "si_gypsum": "Gypsum", "si_fluorite": "Fluorite"}


def _logk(k25, dh, tk):
    """Van 't Hoff correction from 25 C; dh in kcal/mol."""
    return k25 + dh * 1000 / (2.302585 * 1.98720) * (1 / 298.15 - 1 / tk)


def _debye(tc):
    tk = tc + 273.15
    d = (1 - (tc - 3.9863) ** 2 * (tc + 288.9414) / (508929.2 * (tc + 68.12963))
         + 0.011445 * np.exp(-374.3 / tc.clip(0.1)))
    eps = 2727.586 + 0.6224107 * tk - 466.9151 * np.log(tk) - 52000.87 / tk
    return 1.82483e6 * np.sqrt(d) * (eps * tk) ** -1.5, 50.2916 * np.sqrt(d) * (eps * tk) ** -0.5


def saturation_indices(df: pd.DataFrame, temperature: float = 25.0, density: float = 1.0) -> pd.DataFrame:
    """Saturation indices, log CO2 pressure (atm) and ionic strength (mol/kg) of every sample.

    Needs pH and Ca, Mg, Na, HCO3, Cl and SO4 in mg/L; K, CO3, NO3 and F are zero when blank. A ``temp``
    column (degrees C) is used where filled in, else ``temperature``. HCO3 and CO3 together are read as
    the alkalinity. Rows without the data give NaN; fluorite needs a measured fluoride above zero."""
    n = len(df)

    def col(c, blank=np.nan):
        v = pd.to_numeric(df[c], errors="coerce") if c in df else pd.Series(np.nan, index=df.index)
        return v.fillna(blank).to_numpy(float)

    mg_l = {i: col(i, 0.0 if i in ("k", "co3", "no3", "f") else np.nan) for i in MOLAR}
    ph = col("ph")
    tc = np.where(np.isfinite(col("temp")), col("temp"), temperature)
    tk = tc + 273.15
    names = ["si_calcite", "si_dolomite", "si_gypsum", "si_fluorite", "log_pco2", "ionic_strength"]
    out = pd.DataFrame(np.nan, index=df.index, columns=names)
    if not n:
        return out
    water = density - sum(np.nan_to_num(v) for v in mg_l.values()) * 1e-6     # kg of water in a litre
    tot = {i: mg_l[i] / 1000 / MOLAR[i] / water for i in MOLAR}
    alk = tot["hco3"] + 2 * tot["co3"]
    a_dh, b_dh = _debye(tc)
    lt = np.log10(tk)
    ah = 10.0 ** -ph
    kw = 10 ** _logk(-14.0, 13.362, tk)
    k1 = 10 ** (-356.3094 - 0.06091964 * tk + 21834.37 / tk + 126.8339 * lt - 1684915 / tk ** 2)
    k2 = 10 ** (-107.8871 - 0.03252849 * tk + 5151.79 / tk + 38.92561 * lt - 563713.9 / tk ** 2)
    kh = 10 ** (108.3865 + 0.01985076 * tk - 6919.53 / tk - 40.45154 * lt + 669365 / tk ** 2)
    kp = {p: 10 ** _logk(v[3], v[4], tk) for p, v in PAIRS.items()}

    free = {i: tot[i].copy() for i in ("ca", "mg", "na", "k", "cl", "so4", "no3", "f")}
    hco3 = alk.copy()
    pair = {p: np.zeros(n) for p in PAIRS}
    co3 = np.zeros(n)
    with np.errstate(all="ignore"):
        for _ in range(200):
            ionic = 0.5 * (sum(free[i] * CHARGE[i] ** 2 for i in free) + hco3 + 4 * co3 + ah + kw / ah
                           + sum(pair[p] * PAIRS[p][2] ** 2 for p in PAIRS))
            root = np.sqrt(ionic)

            def gamma(s, z):
                if z == 0:
                    return 10 ** (0.1 * ionic)
                if s in TJ:
                    size, b = TJ[s]
                    return 10 ** (-a_dh * z * z * root / (1 + b_dh * size * root) + b * ionic)
                return 10 ** (-a_dh * z * z * (root / (1 + root) - 0.3 * ionic))

            g = {i: gamma(i, z) for i, z in CHARGE.items()}
            act = {i: free[i] * g[i] for i in free}
            act.update(h=ah, hco3=hco3 * g["hco3"], co3=co3 * g["co3"])
            old = hco3
            # Binding per unit of free ion, then the mass balances
            for p, (c, a, z, *_r) in PAIRS.items():
                pair[p] = kp[p] * act[c] * act[a] / gamma(p, z)
            new = {}
            for i in free:
                bound = sum(pair[p] for p, v in PAIRS.items() if i in v[:2])
                with np.errstate(divide="ignore", invalid="ignore"):
                    new[i] = np.where(free[i] > 0, tot[i] / (1 + bound / np.where(free[i] > 0, free[i], 1)), tot[i])
            # Alkalinity = HCO3 + 2 CO3 + their pairs + OH - H, all proportional to free HCO3
            r = k2 * g["hco3"] / (ah * g["co3"])                         # CO3 / HCO3
            per = 1 + 2 * r
            for p, (c, a, z, *_r) in PAIRS.items():
                if a == "hco3":
                    per = per + kp[p] * act[c] * g["hco3"] / gamma(p, z)
                elif a == "co3":
                    per = per + 2 * kp[p] * act[c] * r * g["co3"] / gamma(p, z)
            hco3 = np.maximum(alk - kw / ah / g["oh"] + ah / g["h"], 0) / per
            co3 = r * hco3
            step = max(np.nanmax(np.abs(hco3 - old) / np.where(old > 0, old, 1), initial=0),
                       *(np.nanmax(np.abs(new[i] - free[i]) / np.where(free[i] > 0, free[i], 1), initial=0)
                         for i in free))
            free = {i: 0.5 * (free[i] + new[i]) for i in free}
            if step < 1e-9:
                break
        act = {i: np.log10(free[i] * g[i]) for i in free}
        lco3 = np.log10(co3 * g["co3"])
        lhco3 = np.log10(hco3 * g["hco3"])
        osm = 1 - 0.017 * (sum(free.values()) + hco3 + co3 + sum(pair.values()))         # activity of water
        calcite = -171.9065 - 0.077993 * tk + 2839.319 / tk + 71.595 * lt
        out["si_calcite"] = act["ca"] + lco3 - calcite
        out["si_dolomite"] = act["ca"] + act["mg"] + 2 * lco3 - _logk(-17.09, -9.436, tk)
        out["si_gypsum"] = act["ca"] + act["so4"] + 2 * np.log10(osm) - _logk(-4.58, -0.109, tk)
        out["si_fluorite"] = act["ca"] + 2 * act["f"] - _logk(-10.60, 4.69, tk)
        out["log_pco2"] = lhco3 - ph - np.log10(k1) - np.log10(kh)
        out["ionic_strength"] = ionic
        out.attrs["log_activity"] = {**act, "hco3": lhco3, "co3": lco3}
    out = out.replace([np.inf, -np.inf], np.nan)
    need = np.isfinite(ph) & np.all([np.isfinite(mg_l[i]) for i in ("ca", "mg", "na", "hco3", "cl", "so4")], axis=0)
    out[~need | ~(ph > 0) | (ph > 14)] = np.nan
    return out
