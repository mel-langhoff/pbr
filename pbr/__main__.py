"""Provision private accounts and start the local development application."""
import argparse
import getpass
import sqlite3
from .store import make_store, DatabaseUnavailable

def main():
    parser=argparse.ArgumentParser(prog="python -m pbr")
    sub=parser.add_subparsers(dest="command",required=True)
    user=sub.add_parser("create-user",help="Create an invitation-only account")
    user.add_argument("email")
    user.add_argument("--owner",action="store_true",help="Owner can manage all PBR manuscripts.")
    sub.add_parser("init-db",help="Initialize the private database schema")
    run=sub.add_parser("serve",help="Start private local development server")
    run.add_argument("--port",type=int,default=8000)
    args=parser.parse_args()
    if args.command in ("init-db","create-user"):
        try:
            store=make_store()
            if hasattr(store,"initialize"):
                store.initialize()
        except DatabaseUnavailable as exc:
            parser.error(str(exc))
        if args.command=="init-db":
            print("Database initialized.")
            return

        password=getpass.getpass("Password (at least 12 characters): ")
        if password!=getpass.getpass("Confirm password: "):
            parser.error("Passwords do not match.")
        try: store.create_user(args.email,password,"owner" if args.owner else "editor")
        except (ValueError,sqlite3.IntegrityError,DatabaseUnavailable) as exc: parser.error("Could not create this account: "+str(exc))
        print("Account created. Start the app and sign in.")
    else:
        import uvicorn
        uvicorn.run("pbr.app:app",host="127.0.0.1",port=args.port)
if __name__=="__main__":main()
