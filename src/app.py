import os

from flask import Flask, jsonify, request

app = Flask(__name__)


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "llm_provider": os.environ.get("LLM_PROVIDER", "ollama"),
        "ocr_provider": os.environ.get("OCR_PROVIDER", "mock"),
    })


@app.route("/docs/upload", methods=["POST"])
def upload():
    from src.lambdas.upload_handler.handler import handler as upload_handler
    event = _flask_request_to_lambda_event(request)
    result = upload_handler(event, None)
    return app.response_class(
        response=result["body"],
        status=result["statusCode"],
        mimetype="application/json",
    )


@app.route("/jobs/<job_id>", methods=["GET"])
def get_job(job_id: str):
    from src.lambdas.query_handler.handler import handler as query_handler
    event = {"rawPath": f"/jobs/{job_id}", "requestContext": {"http": {"method": "GET"}}, "queryStringParameters": dict(request.args)}
    result = query_handler(event, None)
    return app.response_class(
        response=result["body"],
        status=result["statusCode"],
        mimetype="application/json",
    )


@app.route("/jobs", methods=["GET"])
def list_jobs():
    from src.lambdas.query_handler.handler import handler as query_handler
    event = {
        "rawPath": "/jobs",
        "requestContext": {"http": {"method": "GET"}},
        "queryStringParameters": dict(request.args),
    }
    result = query_handler(event, None)
    return app.response_class(
        response=result["body"],
        status=result["statusCode"],
        mimetype="application/json",
    )


@app.route("/metrics", methods=["GET"])
def metrics():
    from src.lambdas.metrics_handler.handler import handler as metrics_handler
    event = {"queryStringParameters": dict(request.args)}
    result = metrics_handler(event, None)
    return app.response_class(
        response=result["body"],
        status=result["statusCode"],
        mimetype="application/json",
    )


def _flask_request_to_lambda_event(req) -> dict:
    import base64
    body = req.get_data()
    return {
        "headers": dict(req.headers),
        "body": base64.b64encode(body).decode(),
        "isBase64Encoded": True,
        "queryStringParameters": dict(req.args),
        "requestContext": {"http": {"method": req.method}},
        "rawPath": req.path,
    }


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=os.environ.get("FLASK_DEBUG", "0") == "1")
