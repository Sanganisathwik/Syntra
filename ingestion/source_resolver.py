"""
Unified Multi-Source Ingestion Resolver.
Normalizes local files, direct HTTP CSV/XLSX URLs, public Google Sheets links,
and OAuth 2.0 private Google Sheets into raw 2D cell grids: dict[str, list[list[Any]]].
"""

import ipaddress
import re
import socket
from typing import Dict, List, Any, Optional, Tuple
from urllib.parse import urljoin, urlparse
import httpx
from ingestion.sheet_loader import SheetLoader


MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 50 MB cap
MAX_REDIRECTS = 3
REQUEST_TIMEOUT_SECONDS = 15.0
GOOGLE_SHEETS_READONLY_SCOPE = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
GOOGLE_SHEETS_ID_PATTERN = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]+)")
BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal", "metadata"}


class SourceResolutionError(Exception):
    """Raised when a remote file or Google Sheet cannot be resolved safely."""


class SourceResolver:
    """Resolves public/private Google Sheets, direct file URLs, or local payloads."""

    @classmethod
    def extract_google_sheet_id(cls, url: str) -> Optional[str]:
        match = GOOGLE_SHEETS_ID_PATTERN.search(url or "")
        return match.group(1) if match else None

    @classmethod
    async def resolve_url(
        cls,
        url: str,
        oauth_credentials: Optional[Any] = None,
    ) -> Tuple[Dict[str, List[List[Any]]], Dict[str, Any]]:
        """
        Resolves a URL (Google Sheets link or direct .csv/.xlsx link) into raw 2D grids
        and ingestion metadata (source_type, skipped_lines, warnings).
        """
        if not url or not url.strip():
            raise SourceResolutionError("URL must not be empty.")

        clean_url = url.strip()
        sheet_id = cls.extract_google_sheet_id(clean_url)

        if sheet_id:
            if oauth_credentials is not None:
                return await cls.fetch_private_google_sheet(sheet_id, oauth_credentials)
            return await cls.fetch_public_google_sheet(sheet_id)

        return await cls.fetch_direct_file_url(clean_url)

    @classmethod
    async def fetch_public_google_sheet(
        cls,
        spreadsheet_id: str,
    ) -> Tuple[Dict[str, List[List[Any]]], Dict[str, Any]]:
        """
        Fetches all tabs of a publicly shared Google Sheet in a single XLSX export request.
        """
        export_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
        raw_bytes = await cls._stream_url_bytes(export_url)
        tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(raw_bytes)
        meta["source_type"] = "public_google_sheet"
        meta["spreadsheet_id"] = spreadsheet_id
        return tabs, meta

    @classmethod
    async def fetch_direct_file_url(
        cls,
        url: str,
    ) -> Tuple[Dict[str, List[List[Any]]], Dict[str, Any]]:
        """
        Streams a direct .csv or .xlsx URL with a 15-second timeout and 50MB size cap.
        """
        raw_bytes, content_type = await cls._stream_url_bytes(url, return_content_type=True)
        parsed_path = urlparse(url).path.lower()
        filename = parsed_path.rsplit("/", 1)[-1] or "Remote_Source"

        is_excel = (
            parsed_path.endswith((".xlsx", ".xls"))
            or "spreadsheetml" in (content_type or "").lower()
            or "ms-excel" in (content_type or "").lower()
        )
        if is_excel:
            tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(raw_bytes)
            meta["source_type"] = "direct_excel_url"
            return tabs, meta

        tabs, meta = SheetLoader.load_from_csv_bytes_with_meta(raw_bytes, filename=filename)
        meta["source_type"] = "direct_csv_url"
        return tabs, meta

    @classmethod
    async def fetch_private_google_sheet(
        cls,
        spreadsheet_id: str,
        oauth_credentials: Any,
    ) -> Tuple[Dict[str, List[List[Any]]], Dict[str, Any]]:
        """
        Fetches a private Google Sheet via Google Sheets API v4 (readonly scope)
        using a single batched spreadsheets().get(..., includeGridData=True) call.
        """
        try:
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise SourceResolutionError("google-api-python-client is required for OAuth Google Sheets.") from exc

        # Ensure readonly scope when credentials expose scopes
        cred_scopes = getattr(oauth_credentials, "scopes", None)
        if cred_scopes and GOOGLE_SHEETS_READONLY_SCOPE[0] not in cred_scopes:
            if hasattr(oauth_credentials, "with_scopes"):
                oauth_credentials = oauth_credentials.with_scopes(GOOGLE_SHEETS_READONLY_SCOPE)

        service = build("sheets", "v4", credentials=oauth_credentials, cache_discovery=False)
        response = (
            service.spreadsheets()
            .get(spreadsheetId=spreadsheet_id, includeGridData=True)
            .execute()
        )

        tabs_data: Dict[str, List[List[Any]]] = {}
        for sheet in response.get("sheets", []):
            title = sheet.get("properties", {}).get("title", "Sheet1")
            grid: List[List[Any]] = []
            for data_block in sheet.get("data", []):
                for row_data in data_block.get("rowData", []):
                    row_vals: List[Any] = []
                    for cell in row_data.get("values", []):
                        row_vals.append(cls._extract_google_cell_value(cell))
                    grid.append(row_vals)
            tabs_data[title] = grid

        meta = {
            "source_type": "private_google_sheet",
            "spreadsheet_id": spreadsheet_id,
            "skipped_lines": {},
            "warnings": [],
        }
        return tabs_data, meta

    @staticmethod
    def _extract_google_cell_value(cell: Dict[str, Any]) -> Any:
        eff = cell.get("effectiveValue")
        if eff:
            if "numberValue" in eff:
                return eff["numberValue"]
            if "boolValue" in eff:
                return eff["boolValue"]
            if "stringValue" in eff:
                return eff["stringValue"]
            if "errorValue" in eff:
                return eff["errorValue"].get("type")
        return cell.get("formattedValue")

    @classmethod
    def validate_remote_url(cls, url: str) -> str:
        """
        SSRF Firewall: enforces http/https scheme and blocks loopback, private RFC1918,
        link-local/cloud metadata (169.254.169.254), and internal hostnames.
        """
        parsed = urlparse(url)
        if parsed.scheme.lower() not in ("http", "https"):
            raise SourceResolutionError(f"Unsupported URL scheme '{parsed.scheme}': only http/https allowed.")

        hostname = (parsed.hostname or "").strip().lower()
        if not hostname:
            raise SourceResolutionError("URL must include a valid hostname.")
        if hostname in BLOCKED_HOSTNAMES or hostname.endswith((".local", ".internal", ".localhost")):
            raise SourceResolutionError(f"Blocked internal/metadata hostname: '{hostname}'.")

        def _check_ip(ip_str: str) -> None:
            try:
                ip_obj = ipaddress.ip_address(ip_str.split("%")[0])
            except ValueError:
                return
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
                or ip_obj.is_unspecified
            ):
                raise SourceResolutionError(
                    f"SSRF Guard blocked non-public target IP '{ip_str}' for host '{hostname}'."
                )

        # Reject literal private/loopback/metadata IPs immediately
        _check_ip(hostname)

        # Validate DNS-resolved IPs when resolver is reachable
        try:
            addr_infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
            for _, _, _, _, sockaddr in addr_infos:
                if sockaddr and len(sockaddr) >= 1:
                    _check_ip(sockaddr[0])
        except socket.gaierror:
            pass

        return url

    @classmethod
    async def _stream_url_bytes(
        cls,
        url: str,
        return_content_type: bool = False,
    ) -> Any:
        timeout = httpx.Timeout(REQUEST_TIMEOUT_SECONDS)
        current_url = cls.validate_remote_url(url)
        chunks: List[bytes] = []
        total_bytes = 0
        content_type = ""

        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                cls.validate_remote_url(current_url)
                async with client.stream("GET", current_url) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        loc = response.headers.get("location")
                        if not loc:
                            raise SourceResolutionError("Redirect missing Location header.")
                        current_url = urljoin(current_url, loc)
                        continue

                    if response.status_code >= 400:
                        raise SourceResolutionError(
                            f"Failed to fetch URL (HTTP {response.status_code}): {current_url}"
                        )

                    content_length = response.headers.get("content-length")
                    if content_length and int(content_length) > MAX_DOWNLOAD_BYTES:
                        raise SourceResolutionError(
                            f"Remote file exceeds 50MB cap ({int(content_length)} bytes)."
                        )

                    async for chunk in response.aiter_bytes():
                        total_bytes += len(chunk)
                        if total_bytes > MAX_DOWNLOAD_BYTES:
                            raise SourceResolutionError("Remote file stream exceeded 50MB size cap.")
                        chunks.append(chunk)

                    content_type = response.headers.get("content-type", "")
                    break
            else:
                raise SourceResolutionError(f"Exceeded maximum redirects ({MAX_REDIRECTS}).")

        payload = b"".join(chunks)
        if return_content_type:
            return payload, content_type
        return payload
