import argparse
import sys

import icarus.orchestrator as orchestrator


DEFAULT_SESSION_ID = "cli"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="icarus",
        description="Run a single Icarus request through the orchestrator.",
    )
    parser.add_argument(
        "request",
        nargs="?",
        help="Natural-language request to handle.",
    )
    parser.add_argument(
        "--session-id",
        default=DEFAULT_SESSION_ID,
        help="Session id for orchestrator state.",
    )

    decision = parser.add_mutually_exclusive_group()
    decision.add_argument(
        "--approve",
        action="store_true",
        help="Approve the pending confirmation for the session.",
    )
    decision.add_argument(
        "--deny",
        action="store_true",
        help="Deny the pending confirmation for the session.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.approve or args.deny:
        if args.request:
            parser.error("request cannot be supplied with --approve or --deny")
        result = orchestrator.ORCHESTRATOR.resume_confirmation(
            args.session_id,
            approved=args.approve,
        )
    else:
        if not args.request:
            parser.error("request is required unless --approve or --deny is supplied")
        result = orchestrator.ORCHESTRATOR.handle(args.request, args.session_id)

    if result.confirmation.required:
        print(result.confirmation.prompt)
        return 0

    if result.execution is None:
        print("No execution result returned.")
        return 1

    print(result.execution.final_response)
    return 0 if result.execution.status.value == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
