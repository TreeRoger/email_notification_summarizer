# Email Keyword Summary

This script connects to your mailbox via IMAP, finds emails containing a keyword, and writes a text summary report.

## 1) Requirements

- Python 3.9+
- IMAP enabled on your mailbox
- For Gmail/Outlook/Yahoo: use an app password (recommended) instead of your main account password

## 2) Set credentials (environment variables)

```bash
export EMAIL_PROVIDER=gmail
export EMAIL_USERNAME="you@example.com"
```

If you prefer, skip `EMAIL_APP_PASSWORD` and the script will prompt for it securely.

Optional:

```bash
export EMAIL_FOLDER="INBOX"
export DAYS_BACK=365
export MAX_EMAILS=500
export SINCE_DATE="2026-01-01"
```

If you use a custom mail host, skip `EMAIL_PROVIDER` and set:

```bash
export IMAP_HOST="imap.yourdomain.com"
```

## 3) Run

```bash
python email_keyword_summary.py --keyword "asian night market"
```

Output is written to:

- `email_summary.txt`

You can customize output file:

```bash
python email_keyword_summary.py --keyword "asian night market" --output "asian_night_market_summary.txt"
```

## Notes

- You can set `--since "1/1/26"` (or `--since "2026-01-01"`) to scan from a fixed date onward.
- If `--since` is not provided, it scans from the last `DAYS_BACK` days.
- It includes top senders, common subject tokens, and recent matching email snippets.
