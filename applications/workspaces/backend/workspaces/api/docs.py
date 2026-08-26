"""Helpers for documenting responses that the exception handlers produce.

The handlers translate domain exceptions into status codes without the view
declaring them, so the codes are documented here to keep the published contract
complete.
"""


def doc_responses(mapping) -> dict:
    return {
        "responses": {str(code): {"description": text} for code, text in mapping.items()}
    }
