"""Entry point kept for compatibility: `python main.py` or `uvicorn app.main:app`."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.main:create_app", factory=True, host="127.0.0.1", port=8000)  # Docker uses its own CMD
