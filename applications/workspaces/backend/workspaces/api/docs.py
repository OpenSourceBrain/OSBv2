"""Helpers for documenting responses that the exception handlers produce.

The handlers translate domain exceptions into status codes without the view
declaring them, so the codes are documented here to keep the published contract
complete.
"""


def doc_responses(mapping) -> dict:
    return {
        "responses": {str(code): {"description": text} for code, text in mapping.items()}
    }


def no_content():
    """The answer to a DELETE.

    The Flask handlers returned None, which connexion sent as ``204 No Content``
    (the contract documented 200); the clients only check for success.
    """
    from django.http import HttpResponse

    return HttpResponse(status=204)
