"""Small live paired smoke test. Keep raw results in .cache; respect the public request limits."""
import json
import sys
import time
from pathlib import Path

import httpx

from copilot.config import CHUNKS
from copilot.evals.metrics import token_counts
from copilot.lakehouse import read_chunks
from copilot.verify import check_citations

HOST = "https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io"
CASES = {
    "access-clock": ("en", "Under GDPR, can a controller take three months to respond to a complicated access request?"),
    "fees-fr": ("fr", "Un responsable de traitement peut-il facturer ou refuser une demande d’accès répétitive selon le RGPD ?"),
    "marketing": ("en", "Under GDPR can a company keep profiling me for direct marketing after I object?"),
    "recipients-fr": ("fr", "Après une rectification, le RGPD oblige-t-il à prévenir les destinataires des données et à me dire qui ils sont ?"),
    "records": ("en", "Does a 100-person business automatically qualify for the GDPR processing records exemption?"),
    "age-fr": ("fr", "Le RGPD fixe-t-il partout à 16 ans l’âge du consentement pour un service en ligne offert directement à un enfant ?"),
    "copies": ("en", "Under GDPR can a controller charge me for a second copy of my personal data, and how much?"),
    "dpo-fr": ("fr", "Le délégué à la protection des données peut-il exercer d’autres missions dans l’entreprise selon le RGPD ?"),
    "dpo": ("en", "Under GDPR who can instruct a data protection officer on how to perform their tasks, and who do they report to?"),
    "processor-fr": ("fr", "Selon le RGPD, qui le sous-traitant doit-il avertir après une violation de données personnelles et dans quel délai ?"),
    "assign": ("en", "Under the AI Act, who may a deployer assign to oversee a high-risk AI system?"),
    "oversight": ("en", "Under the AI Act, what risks should human oversight of a high-risk system minimise? Does this include misuse?"),
    "cv-fr": ("fr", "Une IA qui filtre les CV pour un recrutement est-elle classée à haut risque ?"),
    "rank-en": ("en", "Under the AI Act, is a tool that ranks job applicants high-risk?"),
    "fatal-en": ("en", "How soon must a provider report a serious incident involving a high-risk AI system if someone died?"),
    "rectify-fr": ("fr", "Le RGPD me permet-il de faire compléter des données personnelles incomplètes ?"),
    "withdraw": ("fr", "Est-il aussi facile de retirer mon consentement que de le donner selon le RGPD ?"),
    "portable": ("en", "Under GDPR, when can I have my personal data sent directly to another controller?"),
    "literacy": ("en", "Which staff need AI literacy under the AI Act?"),
    "effects-fr": ("fr", "Le RGPD permet-il de refuser une décision prise uniquement par un traitement automatisé ?"),
    "terms-en": ("en", "Under GDPR, what must a contract between a controller and a processor include?"),
    "death-fr": ("fr", "Un incident grave lié à un système d’IA à haut risque a causé un décès. Quel est le délai de notification du fournisseur ?"),
    "bot": ("en", "Under the AI Act, must providers tell people that they are chatting with AI?"),
    "scope": ("fr", "Quelle est la durée de conservation des vidéos imposée par la loi nationale française ?"),
    "breach": ("en", "How quickly must a personal data breach be notified to the supervisory authority?"),
    "risk": ("fr", "Le classement des candidatures par IA relève-t-il des systèmes à haut risque ?"),
    "premise": ("en", "Does GDPR give a controller 30 days to report a personal data breach to the authority?"),
}
for row in Path(__file__).with_name("benchmarks").joinpath("claim-failures.jsonl").read_text("utf8").splitlines():
    case = json.loads(row)
    CASES[case["id"]] = case["lang"], case["question"]


def main(run, *ids):
    chunks = {c["chunk_id"]: c for c in read_chunks(CHUNKS)}
    out = Path(".cache") / run
    out.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=HOST, timeout=100) as api:
        assert api.get("/api/health").raise_for_status().json()["ready"]
        for key in ids:
            lang, question = CASES[key]
            start = time.monotonic()
            result = api.post("/api/ask", json={"lang": lang, "question": question}).raise_for_status().json()
            result["elapsed"] = round(time.monotonic() - start, 2)
            (out / f"{key}.json").write_text(json.dumps(result, ensure_ascii=False), "utf8")
            cites = result["citations"]
            retrieved = {s["label"]: s["chunk_id"] for s in result["sources"]}
            assert all(retrieved.get(c["label"]) == c["chunk_id"] for c in cites)
            checks = check_citations([dict(source=c["label"], quote=c["quote"]) for c in cites],
                                     {c["label"]: chunks[c["chunk_id"]] for c in cites})
            assert all(c.valid and c.reason == "ok" for c in checks)
            if result["status"] in ("verified", "partially_verified"):
                assert cites and result["claim_check"] == "supported"
                assert len(result["line_sources"]) == len([s for s in result["answer"].splitlines() if s.strip()])
                assert all(g and set(g) <= {c["label"] for c in cites} for g in result["line_sources"])
            tokens = token_counts([result["usage"]])
            print(key, result["status"], result.get("coverage"), result["claim_check"], result["elapsed"],
                  len(cites), tokens["uncached_input"], tokens["uncached_output"], flush=True)
            if result.get("error_kind") == "budget":
                print("Daily limit reached; stopping this batch.", flush=True)
                break


if __name__ == "__main__":
    main(*sys.argv[1:])
