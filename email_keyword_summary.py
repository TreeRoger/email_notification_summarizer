#!/usr/bin/env python3
"""
Search emails by keyword using IMAP and generate a summary report.

Usage:
  python email_keyword_summary.py --keyword "asian night market"
"""

from __future__ import annotations

import argparse
import datetime as dt
import email
import getpass
import imaplib
import os
import re
import ssl
import sys
from collections import Counter
from dataclasses import dataclass
from email.header import decode_header
from email.message import Message
from html import unescape
from pathlib import Path
from typing import List, Optional


@dataclass
class EmailRecord:
    subject: str
    sender: str
    date: str
    body_snippet: str


def decode_mime_header(value: Optional[str]) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded_chunks = []
    for part, charset in parts:
        if isinstance(part, bytes):
            decoded_chunks.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            decoded_chunks.append(part)
    return "".join(decoded_chunks).strip()


def html_to_text(html: str) -> str:
    # Minimal HTML to text conversion without third-party packages.
    text = re.sub(r"<\s*br\s*/?\s*>", "\n", html, flags=re.IGNORECASE)
    text = re.sub(r"</\s*p\s*>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def get_message_text(msg: Message) -> str:
    plain_parts: List[str] = []
    html_parts: List[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_maintype() == "multipart":
                continue
            content_disposition = str(part.get("Content-Disposition", "")).lower()
            if "attachment" in content_disposition:
                continue
            content_type = part.get_content_type()
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if content_type == "text/plain":
                plain_parts.append(decoded)
            elif content_type == "text/html":
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload is not None:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                plain_parts.append(decoded)

    if plain_parts:
        text = "\n".join(plain_parts)
    elif html_parts:
        text = "\n".join(html_to_text(x) for x in html_parts)
    else:
        text = ""

    text = re.sub(r"\s+", " ", text).strip()
    return text


def get_imap_host(provider: str, custom_host: Optional[str]) -> str:
    if custom_host:
        return custom_host
    lookup = {
        "gmail": "imap.gmail.com",
        "outlook": "outlook.office365.com",
        "yahoo": "imap.mail.yahoo.com",
    }
    if provider not in lookup:
        raise ValueError("Unsupported provider. Use --provider or set --imap-host explicitly.")
    return lookup[provider]


def parse_since_date(raw_since: Optional[str]) -> Optional[dt.datetime]:
    if not raw_since:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y"):
        try:
            return dt.datetime.strptime(raw_since, fmt)
        except ValueError:
            continue
    raise ValueError(
        "Invalid --since date format. Use YYYY-MM-DD or M/D/YY (example: 1/1/26)."
    )


def resolve_password(args: argparse.Namespace) -> str:
    if args.password:
        return args.password
    prompted = getpass.getpass("Email app password: ").strip()
    if not prompted:
        raise ValueError("Password cannot be empty.")
    return prompted


def imap_search(
    host: str,
    username: str,
    password: str,
    folder: str,
    keyword: str,
    days_back: int,
    since: Optional[dt.datetime],
    max_emails: int,
) -> List[EmailRecord]:
    context = ssl.create_default_context()
    records: List[EmailRecord] = []

    with imaplib.IMAP4_SSL(host, 993, ssl_context=context) as client:
        client.login(username, password)
        status, _ = client.select(folder, readonly=True)
        if status != "OK":
            raise RuntimeError(f"Failed to select mailbox folder: {folder}")

        effective_since = since or (dt.datetime.now() - dt.timedelta(days=days_back))
        since_date = effective_since.strftime("%d-%b-%Y")
        status, data = client.search(None, "SINCE", since_date)
        if status != "OK":
            raise RuntimeError("IMAP search failed")

        email_ids = data[0].split()
        for eid in reversed(email_ids):
            if len(records) >= max_emails:
                break

            status, msg_data = client.fetch(eid, "(RFC822)")
            if status != "OK" or not msg_data:
                continue

            raw = msg_data[0][1] if isinstance(msg_data[0], tuple) else None
            if raw is None:
                continue

            msg = email.message_from_bytes(raw)
            subject = decode_mime_header(msg.get("Subject"))
            sender = decode_mime_header(msg.get("From"))
            date = decode_mime_header(msg.get("Date"))
            body = get_message_text(msg)

            haystack = f"{subject}\n{body}".lower()
            if keyword.lower() not in haystack:
                continue

            snippet = body[:300].strip()
            records.append(
                EmailRecord(
                    subject=subject or "(no subject)",
                    sender=sender or "(unknown sender)",
                    date=date or "(unknown date)",
                    body_snippet=snippet,
                )
            )

    return records


def summarize_records(keyword: str, records: List[EmailRecord]) -> str:
    if not records:
        return f'No matching emails found for keyword "{keyword}".'

    sender_counts = Counter(r.sender for r in records)
    subject_words = Counter()
    stopwords = {
        "the",
        "a",
        "an",
        "and",
        "for",
        "to",
        "of",
        "in",
        "on",
        "re",
        "fw",
        "fwd",
        "with",
        "is",
        "are",
        "at",
        "night",
        "market",
        "asian",
    }
    for r in records:
        for token in re.findall(r"[A-Za-z0-9']+", r.subject.lower()):
            if len(token) > 2 and token not in stopwords:
                subject_words[token] += 1

    top_senders = sender_counts.most_common(5)
    top_subject_tokens = subject_words.most_common(8)

    lines = []
    lines.append(f'Keyword searched: "{keyword}"')
    lines.append(f"Matched emails: {len(records)}")
    lines.append("")
    lines.append("Top senders:")
    if top_senders:
        for sender, count in top_senders:
            lines.append(f"- {sender}: {count}")
    else:
        lines.append("- (none)")

    lines.append("")
    lines.append("Common subject keywords:")
    if top_subject_tokens:
        for word, count in top_subject_tokens:
            lines.append(f"- {word}: {count}")
    else:
        lines.append("- (none)")

    lines.append("")
    lines.append("Recent matching emails:")
    for idx, r in enumerate(records[:20], start=1):
        lines.append(f"{idx}. Subject: {r.subject}")
        lines.append(f"   From: {r.sender}")
        lines.append(f"   Date: {r.date}")
        lines.append(f"   Snippet: {r.body_snippet or '(no text body)'}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Email keyword search and summary via IMAP.")
    parser.add_argument("--keyword", required=True, help="Keyword/phrase to search for.")
    parser.add_argument(
        "--provider",
        choices=["gmail", "outlook", "yahoo"],
        default=os.getenv("EMAIL_PROVIDER", "gmail"),
        help="Email provider preset (default: gmail). Ignored if --imap-host is set.",
    )
    parser.add_argument(
        "--imap-host",
        default=os.getenv("IMAP_HOST"),
        help="Custom IMAP host (e.g. imap.example.com).",
    )
    parser.add_argument(
        "--username",
        default=os.getenv("EMAIL_USERNAME"),
        help="Email username/login. Can also be set with EMAIL_USERNAME.",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("EMAIL_APP_PASSWORD"),
        help="Email password/app password. If omitted, you will be prompted securely.",
    )
    parser.add_argument(
        "--folder",
        default=os.getenv("EMAIL_FOLDER", "INBOX"),
        help="Mailbox folder to search (default: INBOX).",
    )
    parser.add_argument(
        "--days-back",
        type=int,
        default=int(os.getenv("DAYS_BACK", "365")),
        help="Only scan emails since N days ago (default: 365). Ignored when --since is set.",
    )
    parser.add_argument(
        "--since",
        default=os.getenv("SINCE_DATE"),
        help="Start date for email scan. Examples: 2026-01-01 or 1/1/26.",
    )
    parser.add_argument(
        "--max-emails",
        type=int,
        default=int(os.getenv("MAX_EMAILS", "500")),
        help="Maximum matching emails to include (default: 500).",
    )
    parser.add_argument(
        "--output",
        default="email_summary.txt",
        help="Output file path for summary report (default: email_summary.txt).",
    )
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if not args.username:
        raise ValueError("Missing username. Pass --username or set EMAIL_USERNAME.")
    if args.days_back <= 0:
        raise ValueError("--days-back must be greater than 0.")
    if args.max_emails <= 0:
        raise ValueError("--max-emails must be greater than 0.")
    parse_since_date(args.since)


def main() -> int:
    args = parse_args()
    try:
        validate_args(args)
        host = get_imap_host(args.provider, args.imap_host)
        password = resolve_password(args)
        records = imap_search(
            host=host,
            username=args.username,
            password=password,
            folder=args.folder,
            keyword=args.keyword,
            days_back=args.days_back,
            since=parse_since_date(args.since),
            max_emails=args.max_emails,
        )
        report = summarize_records(args.keyword, records)
        output_path = Path(args.output)
        output_path.write_text(report, encoding="utf-8")
        print(f"Done. Found {len(records)} matching emails.")
        print(f"Summary saved to: {output_path.resolve()}")
        return 0
    except imaplib.IMAP4.error as exc:
        print(f"IMAP login/search error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
