"""Check access to EXCERPT's MongoDB database without writing or displaying data."""

import os
import sys

from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError, ServerSelectionTimeoutError


def check():
    uri = os.getenv("EXCERPT_MONGODB_URI", "")
    if (
        not uri.startswith(("mongodb+srv://", "mongodb://"))
        or any(c.isspace() for c in uri)
        or "<" in uri
        or ">" in uri
    ):
        return "Set EXCERPT_MONGODB_URI to a complete MongoDB URI without placeholders."
    try:
        with MongoClient(
            uri, serverSelectionTimeoutMS=8000, connectTimeoutMS=8000, timeoutMS=12000
        ) as client:
            client.admin.command("ping")
            client.excerpt.list_collection_names()
    except OperationFailure:
        return "Check the database user's credentials and permissions on excerpt."
    except ServerSelectionTimeoutError:
        return "Check cluster availability, network access, DNS and the Atlas IP access list."
    except (PyMongoError, ValueError, OSError):
        return "Check URI encoding, DNS and MongoDB connection settings."
    return None


def main():
    if error := check():
        print(error, file=sys.stderr)
        return 1
    print("Connected to MongoDB. Database excerpt is readable. Writes were not tested.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
