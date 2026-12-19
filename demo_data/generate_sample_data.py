"""
Generates realistic, messy enterprise multi-tab spreadsheets for testing and demonstration:
- Scenario A: B2B SaaS (Deals, Accounts, Marketing Spend) with offset header rows & trailing totals
- Scenario B: E-Commerce with disjoint table islands and Cartesian fan-out join traps
"""

import os
import numpy as np
import pandas as pd


def generate_saas_multi_tab_excel(filepath: str = "demo_data/saas_growth_dirty.xlsx"):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    writer = pd.ExcelWriter(filepath, engine="openpyxl")

    np.random.seed(42)
    n_deals = 120

    # Tab 1: Deals (With dirty metadata banner and trailing total)
    dates = pd.date_range("2024-01-01", periods=n_deals, freq="D").strftime("%Y-%m-%d")
    accounts = [f"ACC_{np.random.randint(100, 130)}" for _ in range(n_deals)]
    amounts = np.random.choice([1200, 3500, 8000, 15000, 45000], size=n_deals)
    stages = np.random.choice(["Closed Won", "Closed Won", "Closed Lost", "Negotiation"], size=n_deals)
    reps = np.random.choice(["Sarah Connor", "John Doe", "Alex Chen", "Elena Rostova"], size=n_deals)

    deals_raw = [
        ["CONFIDENTIAL - Q1/Q2 B2B PIPELINE AUDIT", None, None, None, None, None],
        ["Generated: 2024-06-30 | Currency: USD", None, None, None, None, None],
        [None, None, None, None, None, None],  # Blank offset
        ["deal_id", "created_date", "account_id", "deal_amount", "stage", "rep_name"]
    ]

    for i in range(n_deals):
        deals_raw.append([
            f"DEAL_{1000+i}", dates[i], accounts[i], f"${amounts[i]:,}", stages[i], reps[i]
        ])

    # Add trailing total row
    deals_raw.append(["Grand Total", None, None, f"${amounts.sum():,}", None, None])

    df_deals_raw = pd.DataFrame(deals_raw)
    df_deals_raw.to_excel(writer, sheet_name="Deals_Pipeline", header=False, index=False)

    # Tab 2: Accounts
    unique_accs = [f"ACC_{i}" for i in range(100, 130)]
    tiers = np.random.choice(["Enterprise", "Mid-Market", "SMB"], size=len(unique_accs), p=[0.2, 0.4, 0.4])
    countries = np.random.choice(["United States", "United Kingdom", "Germany", "Canada"], size=len(unique_accs))
    df_acc = pd.DataFrame({
        "account_id": unique_accs,
        "company_name": [f"Acme Corp {i}" for i in range(len(unique_accs))],
        "tier": tiers,
        "country": countries,
    })
    df_acc.to_excel(writer, sheet_name="Account_Master", index=False)

    # Tab 3: Marketing Spend (Daily)
    spend_dates = pd.date_range("2024-01-01", "2024-04-30", freq="D").strftime("%Y-%m-%d")
    channels = np.random.choice(["Google Ads", "LinkedIn", "Organic Search", "Events"], size=len(spend_dates))
    spends = np.random.uniform(200, 1500, size=len(spend_dates)).round(2)
    clicks = np.random.randint(50, 450, size=len(spend_dates))
    conversions = (clicks * np.random.uniform(0.02, 0.08, size=len(spend_dates))).astype(int)

    df_mkt = pd.DataFrame({
        "date": spend_dates,
        "channel": channels,
        "ad_spend": [f"${s:,.2f}" for s in spends],
        "clicks": clicks,
        "conversions": conversions,
    })
    df_mkt.to_excel(writer, sheet_name="Marketing_Spend", index=False)

    writer.close()
    print(f"Created messy SaaS Excel at: {filepath}")


def generate_trap_audit_excel(filepath: str = "demo_data/enterprise_trap_audit.xlsx"):
    """
    Generates a showcase multi-tab workbook with 5 intentional planted traps:
    1) Offset banner + trailing Grand Total row on Transactions
    2) Parenthetical accounting negatives like ($1,250.00)
    3) Ambiguous DD/MM vs MM/DD slash dates (04/05/2025)
    4) Duplicate Region keys in Region_Targets creating a 1:N fan-out join trap
    5) Uncalculated Excel formula cells without cached values on Summary_Formulas
    """
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
        tx_rows = [
            ["Q2 ENTERPRISE LEDGER — AUDIT SHOWCASE", None, None, None, None, None],
            ["Prepared by Finance Ops | Includes Credit Notes", None, None, None, None, None],
            [None, None, None, None, None, None],
            ["tx_id", "order_date", "region", "product", "gross_sales", "units"],
            ["TX-201", "01/05/2025", "North America", "Enterprise Suite", "$12,400.00", 4],
            ["TX-202", "02/05/2025", "EMEA", "Analytics Core", "$8,500.00", 5],
            ["TX-203", "03/05/2025", "EMEA", "Credit Adjustment", "($1,250.00)", 1],
            ["TX-204", "04/05/2025", "APAC", "Cloud Sync", "$9,600.00", 6],
            ["TX-205", "05/05/2025", "North America", "Enterprise Suite", "$18,000.00", 6],
            ["TX-206", "06/05/2025", "APAC", "Analytics Core", "$6,400.00", 4],
            ["TX-207", "07/05/2025", "EMEA", "Enterprise Suite", "$14,200.00", 5],
            ["TX-208", "08/05/2025", "North America", "Cloud Sync", "$7,100.00", 3],
            ["Grand Total", None, None, None, "$74,950.00", 34],
        ]
        pd.DataFrame(tx_rows).to_excel(writer, sheet_name="Transactions", header=False, index=False)

        # Duplicate EMEA rows -> classic fan-out trap if blindly joined without pre-aggregation
        targets_df = pd.DataFrame({
            "region": ["North America", "EMEA", "EMEA", "APAC"],
            "territory_mgr": ["Dana Scully", "Marcus Vance", "Elena Vance", "Kenji Sato"],
            "quarterly_quota": [40000.0, 22000.0, 22000.0, 18000.0],
        })
        targets_df.to_excel(writer, sheet_name="Region_Targets", index=False)

        # Sheet with raw uncached Excel formulas (openpyxl writes <f> without <v>)
        wb = writer.book
        ws = wb.create_sheet("Summary_Formulas")
        ws.append(["region", "booked_revenue", "cost_estimate", "calculated_margin"])
        ws.append(["North America", 37500, 12000, "=B2-C2"])
        ws.append(["EMEA", 21450, 7500, "=B3-C3"])
        ws.append(["APAC", 16000, 5200, "=B4-C4"])

    print(f"Created Enterprise Trap Audit Excel at: {filepath}")


if __name__ == "__main__":
    generate_saas_multi_tab_excel()
    generate_trap_audit_excel()
