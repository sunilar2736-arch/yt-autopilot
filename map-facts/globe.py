"""Render a local orthographic Blue Marble plate. East positive, angles in degrees."""

import json, numpy as np, cv2 as cv
from pathlib import Path

A = Path(__file__).resolve().parent / "assets"
DB = json.loads((A / "atlas.json").read_text())
cv.setNumThreads(2)


def project(lon, lat, a, b):
    l, p, q = np.radians(np.asarray(lon) - a), np.radians(lat), np.radians(b)
    return (
        np.cos(p) * np.sin(l),
        np.sin(q) * np.cos(p) * np.cos(l) - np.cos(q) * np.sin(p),
        np.sin(p) * np.sin(q) + np.cos(q) * np.cos(p) * np.cos(l),
    )


def globe(a, b, N=3500, borders=True):
    img = cv.imread(str(A / "marble.jpg"))
    res = np.empty((N, N, 3), np.uint8)
    q = np.radians(b)
    for i in range(0, N, 100):
        y, x = np.ogrid[i : min(i + 100, N), :N]
        x = (x - N / 2) / (N / 2)
        y = (N / 2 - y) / (N / 2)
        r = x * x + y * y
        z = np.sqrt(np.maximum(0, 1 - r))
        lon = np.arctan2(x, z * np.cos(q) - y * np.sin(q))
        lat = np.arcsin(np.clip(z * np.sin(q) + y * np.cos(q), -1, 1))
        m = cv.remap(
            img,
            ((np.degrees(lon) + a + 180) * 30).astype("f"),
            ((90 - np.degrees(lat)) * 30).astype("f"),
            cv.INTER_LINEAR,
            borderMode=cv.BORDER_WRAP,
        ).astype("f")
        m = (m - 70) * 1.11 + 76
        m += (m[:, :, 0:1] > m[:, :, 2:3] * 1.26) * [14, 25, 7]
        m *= np.clip(0.98 - y[:, :, None] * -0.16 - x[:, :, None] * 0.19, 0.58, 1.2)
        m += (np.maximum(0, 1 - z) ** 2.3)[:, :, None] * [149, 91, 47]
        m = np.where(
            r[:, :, None] > 1,
            np.array([23, 10, 4])
            + np.exp(-14 * np.maximum(0, r - 1))[:, :, None] * [125, 63, 14],
            m,
        )
        res[i : i + 100] = np.clip(m, 0, 255)
    if borders:
        layer = res.copy()
        for *_, parts in DB.values():
            for p in parts:
                x, y, z = project(*np.array(p).T, a, b)
                if z.min() > 0.05:
                    cv.polylines(
                        layer,
                        [np.rint((np.stack((x, y), 1) + 1) * (N / 2)).astype("int32")],
                        True,
                        (238, 251, 255),
                        1,
                        cv.LINE_AA,
                    )
        res = cv.addWeighted(layer, 0.29, res, 0.71, 0)
    return res


if __name__ == "__main__":
    cv.imwrite(str(A / "bering.jpg"), globe(-168.99, 65.77, 4800), [1, 95])
