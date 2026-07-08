import argparse
import json

from .config import LearnerConfig
from .eval import evaluate_recall, report_to_json as recall_eval_to_json
from .learner import MemoryLearner
from .mcp_client import McpClient


def build_parser():
    parser = argparse.ArgumentParser(prog="secondbrain_learner")
    subparsers = parser.add_subparsers(dest="command")
    run_once = subparsers.add_parser("run-once", help="run one daily learning pass")
    run_once.add_argument("--dry-run", action="store_true", help="write reports without saving memories")
    subparsers.add_parser("eval-recall", help="evaluate whether key SecondBrain memories can be recalled")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run-once":
        config = LearnerConfig.from_env()
        if args.dry_run:
            config = LearnerConfig(
                mcp_url=config.mcp_url,
                mcp_bearer_token=config.mcp_bearer_token,
                openai_base_url=config.openai_base_url,
                openai_api_key=config.openai_api_key,
                openai_model=config.openai_model,
                data_dir=config.data_dir,
                window_hours=config.window_hours,
                max_summaries=config.max_summaries,
                auto_save_confidence=config.auto_save_confidence,
                review_confidence=config.review_confidence,
                dry_run=True,
                delete_enabled=config.delete_enabled,
            )
        report = MemoryLearner(config).run_once()
        print(json.dumps({"date": report["date"], "saved": len(report["saved"]), "review": len(report["review"]), "rejected": len(report["rejected"]), "dry_run": report["dry_run"]}, ensure_ascii=False))
        return 0
    if args.command == "eval-recall":
        config = LearnerConfig.from_env()
        mcp = McpClient(config.mcp_url, config.mcp_bearer_token)
        print(recall_eval_to_json(evaluate_recall(mcp)))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
