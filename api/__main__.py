import uvicorn

if __name__ == "__main__":
    uvicorn.run("api.main:app_padrao", factory=True, host="0.0.0.0", port=8000)
