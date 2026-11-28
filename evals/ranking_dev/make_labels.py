"""Writes the frozen listing-relevance development set (labels_2026-11-28.json) and the compact pool snapshot.

Labels were written by Claude Code on 2026-11-28 from listing titles and locations only, BEFORE the ranking change,
and are committed before it. They are listing-relevance labels for ranking (would this listing be worth showing the
Scout for this profile?), not eligibility judgments: no full requirements were read.

Scale: 2 = the candidate's occupation at a plausible level; 1 = transferable or adjacent role worth investigating;
0 = wrong occupation, clearly wrong seniority (intern/new-grad or director+ for these profiles), or a word collision.
Kinds: core, transferable, wrong_occupation, wrong_seniority, collision, wrong_location.

The pool is the saved U.S./unknown listing pool of the live Renata search (2026-11-28; 5,107 listings from 24
boards). It is the same board data every profile would see, so it serves all profiles. Development only: these
labels were visible while the ranker was changed and are not a held-out evaluation.

    python evals/ranking_dev/make_labels.py <saved listing_pool.json>
"""
import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (identity, label, kind)
RENATA = [
    # core: warehouse / distribution / inventory / materials management at manager-supervisor-lead level
    ("greenhouse:flexport:8396840", 2, "core"),            # Operations Manager | Phillipsburg Warehouse
    ("greenhouse:flexport:8070801", 2, "core"),            # Senior Operations Manager | Phillipsburg Warehouse
    ("greenhouse:flexport:8029374", 2, "core"),            # Area Manager | Dallas Warehouse
    ("greenhouse:flexport:8082850", 2, "core"),            # Site Leader | Dallas Warehouse
    ("greenhouse:faire:8935839002", 2, "core"),            # Warehouse GM
    ("greenhouse:thrivemarket:4453552009", 2, "core"),     # Area Manager - Frozen Fulfillment
    ("greenhouse:relativity:8854336002", 2, "core"),       # Manager, Materials Management
    ("greenhouse:andurilindustries:5270133007", 2, "core"),  # Inventory Control Supervisor
    ("greenhouse:andurilindustries:5186086007", 2, "core"),  # Inventory Control Supervisor, Materials
    ("greenhouse:andurilindustries:5252504007", 2, "core"),  # Senior Manager, Inventory Control (Multi-Site)
    ("greenhouse:andurilindustries:4918690007", 2, "core"),  # Senior Warehouse Manager, A&D Hardware
    ("greenhouse:andurilindustries:5253546007", 2, "core"),  # Material Manager, Warehouse
    ("greenhouse:andurilindustries:4918368007", 2, "core"),  # Senior Materials Manager, Warehouse
    ("greenhouse:andurilindustries:5268318007", 2, "core"),  # Sr. Manager, Warehouse Ops Excellence
    ("greenhouse:andurilindustries:5204659007", 2, "core"),  # Supervisor, Federal Materials
    ("greenhouse:andurilindustries:5138477007", 2, "core"),  # Supervisor, Materials
    ("greenhouse:flexport:8011615", 2, "core"),            # Analyst, Transportation & Supply Chain Strategy
    # transferable / adjacent
    ("greenhouse:doordashusa:6338249", 1, "transferable"),   # Warehouse Shift Lead (lower level)
    ("greenhouse:misfitsmarket:8178253003", 1, "transferable"),  # Inventory Lead
    ("greenhouse:andurilindustries:5303560007", 1, "transferable"),  # Manufacturing Operations Manager
    ("greenhouse:andurilindustries:5270951007", 1, "transferable"),  # Export Logistics Manager
    ("greenhouse:andurilindustries:5230788007", 1, "transferable"),  # Logistics Analyst
    ("greenhouse:andurilindustries:5253705007", 1, "transferable"),  # Inventory Control Coordinator
    ("greenhouse:andurilindustries:5300694007", 1, "transferable"),  # Inventory Specialist
    ("greenhouse:relativity:8922020002", 1, "transferable"),  # Logistics Specialist I - Inventory
    ("greenhouse:relativity:8917056002", 1, "transferable"),  # Logistics Specialist I - Transportation
    ("greenhouse:doordashusa:8324659", 1, "transferable"),  # Manager, Dasher & Logistics - Capacity Planning
    ("greenhouse:doordashusa:8227663", 1, "transferable"),  # Sr. Associate, Dasher & Logistics - Regional Ops
    ("greenhouse:doordashusa:8160170", 1, "transferable"),  # Associate Manager, Fulfillment Strategy & Ops
    ("greenhouse:doordashusa:8189143", 1, "transferable"),  # Senior Associate, Fulfillment Strategy & Ops
    ("greenhouse:doordashusa:8374039", 1, "transferable"),  # Senior Manager, Fulfillment Strategy & Ops
    ("greenhouse:faire:8945997002", 1, "transferable"),     # Strategy & Operations Senior Lead, Fulfillment
    ("greenhouse:flyzipline:7818180003", 1, "transferable"),  # Business Operations Manager, Supply Chain
    ("greenhouse:doordashusa:8273901", 1, "transferable"),  # DashMart Supply Chain Profitability S&O
    ("greenhouse:doordashusa:8261844", 1, "transferable"),  # Regional Operations Manager - Drive (Parcel)
    ("greenhouse:andurilindustries:5005246007", 1, "transferable"),  # Operations & Logistics Associate
    ("greenhouse:andurilindustries:5221836007", 1, "transferable"),  # Senior Operations and Logistics Associate
    ("greenhouse:samsara:8327792", 1, "transferable"),      # Supply Chain Program Manager
    ("greenhouse:andurilindustries:5291781007", 1, "transferable"),  # Supply Chain Operations Program Manager
    ("greenhouse:andurilindustries:5136791007", 1, "transferable"),  # Senior Supervisor, Manufacturing Operations
    ("greenhouse:gomotive:8893076002", 1, "transferable"),  # Logistics Coordinator
    # collisions seen in the audit
    ("lever:palantir:2a41a2e2-55a4-4641-a3bf-101b7616dd63", 0, "collision"),  # Contract Operations
    ("greenhouse:andurilindustries:5202215007", 0, "collision"),  # Sr Technical Recruiter, Global Logistics (Contract)
    ("greenhouse:andurilindustries:5229591007", 0, "collision"),  # Sr Technical Recruiter, Manufacturing Ops (Contract)
    ("greenhouse:andurilindustries:5295460007", 0, "collision"),  # Technical Recruiter, Warehousing (Contract)
    ("greenhouse:flyzipline:8042700003", 0, "collision"),   # Director of Country Operations (Kigali)
    ("greenhouse:flyzipline:8215181003", 0, "collision"),   # Country Director (Kigali)
    ("greenhouse:glossier:8209030", 0, "collision"),        # (Seasonal Sales Associate, Part-Time) Editor
    ("greenhouse:relativity:8869613002", 0, "collision"),   # Master NDE Inspector
    ("greenhouse:formlabs:8367800", 0, "collision"),        # Technical Sales Representative (May 2027 Grad)
    ("greenhouse:relativity:8606445002", 0, "collision"),   # Instrumentation and Controls Engineer I
    ("greenhouse:andurilindustries:4985350007", 0, "collision"),  # Production Master Data Analyst
    ("greenhouse:andurilindustries:5185207007", 0, "collision"),  # Contracts Manager
    ("greenhouse:samsara:8302148", 0, "collision"),         # Manager, Contract and Billing
    ("greenhouse:formlabs:8241527", 0, "collision"),        # Materials Scientist
    ("greenhouse:relativity:8827835002", 0, "collision"),   # Materials & Processes Engineer I
    # wrong occupation
    ("greenhouse:flexport:7975365", 0, "wrong_occupation"),  # Senior Software Engineer, Autonomous Freight
    ("greenhouse:instacart:8240305", 0, "wrong_occupation"),  # Senior ML Engineer, Fulfillment
    ("greenhouse:doordashusa:8224336", 0, "wrong_occupation"),  # Staff ML Engineer, Fulfillment Planning
    ("greenhouse:flexport:8337555", 0, "wrong_occupation"),  # Senior Product Manager, Fulfillment
    ("lever:palantir:26c63e91-64bb-4a9d-8b24-f51754bffb83", 0, "wrong_occupation"),  # Supply Chain Security Analyst
    ("greenhouse:andurilindustries:5103907007", 0, "wrong_occupation"),  # AFSIM Operations Analyst
    ("greenhouse:andurilindustries:4481618007", 0, "wrong_occupation"),  # Ops Analyst, Mission Engineering
    ("greenhouse:andurilindustries:5123455007", 0, "wrong_occupation"),  # Quality Control Supervisor
    ("greenhouse:samsara:7555217", 0, "wrong_occupation"),  # Sales Operations Manager
    ("greenhouse:gomotive:8697087002", 0, "wrong_occupation"),  # Sales Operations Manager, Implementation
    ("greenhouse:andurilindustries:5231775007", 0, "wrong_occupation"),  # Lead Analyst, Pricing Operations
    ("lever:palantir:26032bad-d713-429d-8b04-2de7db93b5c3", 0, "wrong_occupation"),  # Procurement Operations Analyst
    ("greenhouse:oscar:8241463", 0, "wrong_occupation"),    # Manager, Network Contracting
    # wrong seniority
    ("greenhouse:flyzipline:7891328003", 0, "wrong_seniority"),  # Supply Chain Business Operations Intern
    ("greenhouse:andurilindustries:5255827007", 0, "wrong_seniority"),  # 2027 Supply Chain Intern
    ("greenhouse:formlabs:8249635", 0, "wrong_seniority"),  # Fulfillment Coordinator - May 2027 Graduates
    ("greenhouse:andurilindustries:5303546007", 0, "wrong_seniority"),  # Director of Supply Chain
    ("greenhouse:andurilindustries:5227702007", 0, "wrong_seniority"),  # Head of Strategic Supply Chain
    ("greenhouse:misfitsmarket:6493435003", 0, "wrong_seniority"),  # Warehouse Associate (hourly)
    ("greenhouse:grovecollaborative:4700260008", 0, "wrong_seniority"),  # Part-Time Weekend Warehouse Associate
    ("greenhouse:andurilindustries:4653930007", 0, "wrong_seniority"),  # Forklift Associate, Warehouse
]

DANA = [
    ("greenhouse:andurilindustries:5230788007", 2, "core"),  # Logistics Analyst
    ("greenhouse:flexport:8011615", 2, "core"),            # Analyst, Transportation & Supply Chain Strategy
    ("greenhouse:doordashusa:8273901", 2, "core"),          # DashMart Supply Chain Profitability S&O (associate)
    ("greenhouse:andurilindustries:5274177007", 1, "transferable"),  # S&OP Planning Analyst
    ("greenhouse:andurilindustries:5267147007", 1, "transferable"),  # Planning Process Analyst
    ("greenhouse:formlabs:8311099", 1, "transferable"),     # Strategy & Operations Analyst
    ("greenhouse:formlabs:8359876", 1, "transferable"),     # Operations Systems Analyst
    ("greenhouse:andurilindustries:5213194007", 1, "transferable"),  # Business Operations Analyst
    ("greenhouse:andurilindustries:5286764007", 1, "transferable"),  # Operations Analyst, Hardware Platform Ops
    ("greenhouse:doordashusa:8227663", 1, "transferable"),  # Sr. Associate, Dasher & Logistics - Regional Ops
    ("greenhouse:doordashusa:8189143", 1, "transferable"),  # Senior Associate, Fulfillment Strategy & Ops
    ("greenhouse:relativity:8917056002", 1, "transferable"),  # Logistics Specialist I - Transportation
    ("greenhouse:relativity:8922020002", 1, "transferable"),  # Logistics Specialist I - Inventory
    ("greenhouse:andurilindustries:5253705007", 1, "transferable"),  # Inventory Control Coordinator
    ("greenhouse:gomotive:8590413002", 1, "transferable"),  # Senior Analyst, Strategic Analytics
    ("greenhouse:faire:8945997002", 1, "transferable"),     # Strategy & Operations Senior Lead, Fulfillment
    ("lever:palantir:5174e95b-2e0a-46f8-8db7-e2c837a0ac94", 0, "collision"),  # Site Reliability Operations Analyst
    ("lever:palantir:d505f854-d339-448b-bf7e-46e2f32cff78", 0, "wrong_occupation"),  # Sales Finance Ops Analyst
    ("greenhouse:samsara:8053880", 0, "wrong_occupation"),  # Senior Sales Operations Analyst
    ("lever:palantir:5f3f9547-2aea-4ac2-995d-e8fa53b16e39", 0, "wrong_occupation"),  # Ops Analyst - US Gov Security
    ("greenhouse:andurilindustries:5103907007", 0, "wrong_occupation"),  # AFSIM Operations Analyst
    ("greenhouse:andurilindustries:4743827007", 0, "wrong_occupation"),  # Senior Analytics Engineer
    ("greenhouse:andurilindustries:5278364007", 0, "wrong_occupation"),  # Quality Engineer, Analytics
    ("greenhouse:instacart:8240305", 0, "wrong_occupation"),  # Senior ML Engineer, Fulfillment
    ("greenhouse:flyzipline:7990420003", 0, "wrong_seniority"),  # Data Analytics Intern
    ("greenhouse:doordashusa:8392790", 0, "wrong_seniority"),  # Director, Analytics - Consumer Growth
    ("greenhouse:faire:8843624002", 0, "wrong_seniority"),  # Strategy & Analytics Senior Director
    ("greenhouse:andurilindustries:5271811007", 0, "wrong_seniority"),  # 2027 Early Career Business Ops Analyst
    ("greenhouse:faire:8935839002", 0, "wrong_seniority"),  # Warehouse GM
    ("greenhouse:flexport:8070801", 0, "wrong_seniority"),  # Senior Operations Manager (warehouse)
    ("greenhouse:andurilindustries:5241685007", 0, "wrong_seniority"),  # Warehouse Associate, Supply Chain
    ("greenhouse:flyzipline:8204699003", 0, "wrong_location"),  # Logistics Analyst, Rwanda
    ("greenhouse:gomotive:8858120002", 0, "wrong_location"),  # Data Analyst II (Lahore/Islamabad)
]

PRIYA = [  # continuous-improvement / process engineer in food manufacturing
    ("greenhouse:flyzipline:8040720003", 2, "core"),        # Industrial Engineer
    ("greenhouse:andurilindustries:4674195007", 2, "core"),  # Industrial Engineer, Warehouse & Manufacturing
    ("greenhouse:andurilindustries:5231150007", 2, "core"),  # Senior Industrial Engineer, Labor Standards
    ("greenhouse:doordashusa:7490108", 1, "transferable"),   # Manufacturing Quality Engineer
    ("greenhouse:formlabs:7391184", 1, "transferable"),      # Operational Excellence Lead
    ("greenhouse:andurilindustries:5265969007", 1, "transferable"),  # Senior Manufacturing Quality Engineer
    ("greenhouse:andurilindustries:5234512007", 0, "wrong_occupation"),  # Controls Engineer, Manufacturing Automation
    ("greenhouse:andurilindustries:5234527007", 0, "wrong_occupation"),  # SCADA Controls Engineer
    ("greenhouse:andurilindustries:5198305007", 0, "wrong_occupation"),  # Electrical Engineer - Manufacturing
    ("greenhouse:andurilindustries:5229590007", 0, "collision"),  # Sr Technical Recruiter, Mfg Engineering (Contract)
    ("greenhouse:andurilindustries:5118136007", 0, "wrong_seniority"),  # Director, Manufacturing Engineering
    ("greenhouse:formlabs:8241527", 0, "wrong_occupation"),  # Materials Scientist
]


def main(pool_path: str) -> None:
    listings = json.loads(Path(pool_path).read_text(encoding="utf-8"))["listings"]
    by_id = {x["identity"]: x for x in listings}
    sets = {}
    for cid, rows in (("renata-okafor", RENATA), ("dana-whitcombe", DANA), ("priya-raman", PRIYA)):
        out = []
        for ident, label, kind in rows:
            x = by_id[ident]  # every labelled listing must be in the saved pool
            out.append({"identity": ident, "employer": x["employer"], "title": x["title"], "location": x["location"],
                        "label": label, "kind": kind})
        assert len({r["identity"] for r in out}) == len(out), cid
        sets[cid] = out
    doc = {"version": "ranking-dev-2026-11-28", "frozen_before_ranking_change": True,
           "pool": "pool_2026-11-28.json.gz (5,107 U.S./unknown listings, saved by the live Renata search)",
           "scale": {"2": "occupation at a plausible level", "1": "transferable or adjacent", "0": "not relevant"},
           "note": __doc__.split("\n\n")[1], "profiles": sets}
    (HERE / "labels_2026-11-28.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                                 newline="\n")
    compact = [{k: x[k] for k in ("identity", "employer", "title", "location", "eligibility")} for x in listings]
    with gzip.open(HERE / "pool_2026-11-28.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"listings": compact}, fh, ensure_ascii=False)
    print({k: len(v) for k, v in sets.items()})


if __name__ == "__main__":
    main(sys.argv[1])
