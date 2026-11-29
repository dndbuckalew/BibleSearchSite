"""Adapt the existing Fly Stage gateway source for synthetic account routes."""

import sys


def extend_gateway(source: str) -> str:
    original_method = "        if method != allowed[path]:"
    original_path = '        if path not in allowed or scope.get("query_string"):'
    original_headers = '\n            if name.lower() == b"content-type"'
    if any(source.count(marker) != 1 for marker in (original_method, original_path, original_headers)):
        raise ValueError("The installed gateway structure does not match the reviewed Stage gateway.")

    return (
        source.replace(
            original_path,
            '''        from backend.account_local_runtime import STAGE_ACCOUNT_ROUTES

        account_route = path in STAGE_ACCOUNT_ROUTES
        if (path not in allowed and not account_route) or scope.get("query_string"):''',
        )
        .replace(
            original_method,
            '        if method not in (STAGE_ACCOUNT_ROUTES[path] if account_route else {allowed[path]}):',
        )
        .replace(
            original_headers,
            '''
            if name.lower() == b"content-type" or (
                account_route and name.lower() in {
                    b"origin", b"x-bta-stage-account-gateway", b"x-bta-stage-account-session",
                }
            )''',
        )
    )


if __name__ == "__main__":
    sys.stdout.write(extend_gateway(sys.stdin.read()))
