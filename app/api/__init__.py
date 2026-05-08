from fastapi.responses import JSONResponse


def not_implemented_response() -> JSONResponse:
    return JSONResponse({"status": "not_implemented"}, status_code=501)
