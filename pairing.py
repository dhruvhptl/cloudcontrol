"""Generate a temporary, scannable image for a CloudControl pairing link."""

import argparse
import io
import os
import tempfile
from pathlib import Path


def qr_assets(url):
    try:
        import qrcode
    except ImportError:
        try:
            import cv2
        except ImportError as error:
            raise RuntimeError('Install QR support with pip install "qrcode[pil]".') from error

        matrix = cv2.QRCodeEncoder_create().encode(url)
        matrix = cv2.copyMakeBorder(matrix, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
        image = cv2.resize(matrix, None, fx=12, fy=12, interpolation=cv2.INTER_NEAREST)
        success, encoded = cv2.imencode(".png", image)
        if not success:
            raise RuntimeError("Could not save the pairing QR code.")
        return encoded.tobytes(), (matrix == 0).tolist()
    else:
        code = qrcode.QRCode()
        code.add_data(url)
        code.make(fit=True)
        buffer = io.BytesIO()
        code.make_image().save(buffer, format="PNG")
        return buffer.getvalue(), code.get_matrix()


def qr_png(url):
    return qr_assets(url)[0]


def terminal_qr(matrix):
    """Draw two QR modules per terminal cell with a white quiet zone."""
    rows = list(matrix)
    if len(rows) % 2:
        rows.append([False] * len(rows[0]))
    colors = {(True, True): "\x1b[30;40m", (True, False): "\x1b[30;107m",
              (False, True): "\x1b[97;40m", (False, False): "\x1b[97;107m"}
    return "\n".join(
        "".join(colors[top, bottom] + "▀" for top, bottom in zip(rows[index], rows[index + 1])) + "\x1b[0m"
        for index in range(0, len(rows), 2)
    )


def show_qr(url):
    data = qr_png(url)
    with tempfile.NamedTemporaryFile(prefix="cloudcontrol-", suffix=".png", delete=False) as image:
        image.write(data)
        path = Path(image.name)

    print(f"Pairing QR: {path}", flush=True)
    if os.name == "nt":
        try:
            os.startfile(str(path))
        except OSError:
            print("Open the QR image at the path above in an image viewer.", flush=True)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    show_qr(parser.parse_args().url)
