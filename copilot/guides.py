"""First drafts for recurring general questions. Require the exact underlying law AND final review."""
from __future__ import annotations

import hashlib
import re

from copilot.retrieval import Hit, fold

_RULES = {
    "effects": ("GDPR Art. 22", (1, 2, 3, 4), "e88758c71eb8252e33a0", "fa26460ebf3e343f2291"),
    "contract": ("GDPR Art. 28", (2, 3, 4, 9), "6e8a5468f5abffa4591c", "26343f50c60a4575544a"),
    "incident": ("AI Act Art. 73", (1, 2, 3, 4, 5, 9, 10), "48597fa8e5159d658ff7", "5f42840bad4d07a31a1a"),
}

_DRAFTS = {
    "effects": (
        """In principle, yes. Under the GDPR, a person has the right not to be subject to a decision based solely on automated processing, including profiling, if it has legal effects or affects them in a similarly significant way.
- Exceptions: the decision is necessary to enter into or perform a contract between the person and the controller, rests on explicit consent, or is authorised by EU or Member State law binding the controller that also provides suitable safeguards for the person’s rights, freedoms and legitimate interests.
- For contract necessity or explicit consent, the controller must safeguard those interests, including at least the rights to human intervention by the controller, to give one’s views and to contest the decision.
- Even under an exception, using special categories of data requires both a ground under Article 9(2)(a) or (g) and suitable safeguards for those rights, freedoms and interests.""",
        """En principe, oui. Le RGPD donne à chacun le droit de ne pas faire l’objet d’une décision fondée exclusivement sur un traitement automatisé, y compris le profilage, si elle produit des effets juridiques ou l’affecte de façon similaire et significative.
- Trois exceptions : la décision est nécessaire pour conclure ou exécuter un contrat entre la personne et le responsable du traitement, repose sur son consentement explicite ou est autorisée par le droit de l’Union ou d’un État membre applicable au responsable et prévoyant des garanties adaptées aux droits, libertés et intérêts légitimes de la personne.
- Pour le contrat ou le consentement explicite, le responsable doit protéger ces intérêts et garantir au minimum le droit d’obtenir une intervention humaine de sa part, d’exprimer son point de vue et de contester la décision.
- Même en cas d’exception, l’utilisation de catégories particulières de données exige à la fois un motif prévu à l’article 9, paragraphe 2, point a) ou g), et des garanties adaptées à ces droits, libertés et intérêts."""),
    "contract": (
        """Use a written contract or other binding legal act under EU or Member State law. Electronic form is allowed. Specify the subject, duration, nature and purpose of processing, data types, categories of people affected and the controller’s rights and obligations.
The processor must:
- Follow documented instructions, including for international transfers. If binding EU or Member State law requires otherwise, inform the controller before processing unless that law prohibits notice on important public interest grounds.
- Ensure authorised staff are bound by confidentiality and implement the security measures required by Article 32.
- Obtain prior specific or general written authorisation for subprocessors. With general authorisation, give advance notice of additions or replacements so the controller can object. Bind subprocessors to the same data protection duties and remain fully liable to the controller for their performance.
- Help the controller respond to rights requests through appropriate technical and organisational measures where possible, given the processing. Assist with Articles 32 to 36 given the processing and available information.
- At the end of the services, return or delete all personal data as the controller chooses and delete copies, unless EU or Member State law requires storage.
- Provide compliance evidence, allow and assist audits and inspections by the controller or its auditor, and immediately flag instructions it considers contrary to EU or Member State data protection law.""",
        """Le contrat ou l’autre acte juridique contraignant prévu par le droit de l’Union ou d’un État membre doit être écrit, y compris sous forme électronique. Précisez l’objet, la durée, la nature et la finalité du traitement, les types de données, les catégories de personnes concernées ainsi que les droits et obligations du responsable du traitement.
Le sous-traitant doit :
- Suivre les instructions documentées, y compris pour les transferts internationaux. Si le droit de l’Union ou d’un État membre qui lui est applicable impose un autre traitement, en informer le responsable au préalable, sauf interdiction légale pour des motifs importants d’intérêt public.
- Garantir la confidentialité des personnes autorisées et prendre les mesures de sécurité exigées par l’article 32.
- Obtenir une autorisation écrite préalable, spécifique ou générale, pour tout autre sous-traitant. En cas d’autorisation générale, annoncer les ajouts ou remplacements envisagés pour permettre au responsable de s’y opposer. Imposer les mêmes obligations de protection des données au sous-traitant ultérieur et rester pleinement responsable de leur exécution envers le responsable du traitement.
- Aider le responsable à répondre aux demandes d’exercice des droits par des mesures techniques et organisationnelles adaptées, dans la mesure du possible compte tenu du traitement. L’aider à respecter les articles 32 à 36 compte tenu du traitement et des informations disponibles.
- En fin de prestation, supprimer ou restituer toutes les données selon le choix du responsable et supprimer les copies, sauf conservation imposée par le droit de l’Union ou d’un État membre.
- Fournir les preuves de conformité, permettre les audits et inspections du responsable ou de son mandataire et y contribuer. Signaler immédiatement toute instruction qui lui paraît contraire au droit européen ou national de la protection des données."""),
    "incident": (
        """Report to the market surveillance authorities where the incident occurred if you provide a high-risk AI system placed on the EU market. The outer limits run from awareness by the provider or, where applicable, the deployer. Do not wait for the deadline.
- General rule: report immediately once the provider establishes a causal link or its reasonable likelihood, within 15 days of awareness at most. Take severity into account.
- Widespread infringement or serious and irreversible disruption of the management or operation of critical infrastructure: immediately, within 2 days of awareness at most.
- Death: immediately when the provider or deployer establishes or suspects a causal link, within 10 days of awareness at most.
If necessary to report on time, submit an incomplete initial report and follow it with a complete one.
For Annex III systems whose providers face equivalent EU reporting duties, only incidents involving breaches of EU obligations protecting fundamental rights are reportable here. That limit also applies to devices and their safety components covered by the medical device regulations specified in Article 73(10); for those, notify the designated national authority where the incident occurred.""",
        """Le fournisseur d’un système d’IA à haut risque mis sur le marché de l’Union signale l’incident aux autorités de surveillance du marché du lieu de l’incident. Les délais maximaux courent dès que le fournisseur ou, le cas échéant, le déployeur en a connaissance. N’attendez pas l’échéance.
- En général : immédiatement dès que le fournisseur établit un lien de causalité ou la probabilité raisonnable d’un tel lien, au plus tard dans les 15 jours suivant la prise de connaissance. Tenez compte de la gravité.
- Infraction de grande ampleur ou perturbation grave et irréversible de la gestion ou du fonctionnement d’infrastructures critiques : immédiatement, au plus tard dans les 2 jours suivant la prise de connaissance.
- Décès : immédiatement dès que le fournisseur ou le déployeur établit ou soupçonne un lien de causalité, au plus tard dans les 10 jours suivant la prise de connaissance.
Si le respect du délai l’exige, un premier rapport incomplet est possible. Un rapport complet doit suivre.
Pour les systèmes de l’annexe III dont le fournisseur est soumis à des obligations de signalement équivalentes en droit de l’Union, seuls les manquements aux obligations européennes protégeant les droits fondamentaux sont à signaler ici. Même limite pour les dispositifs et leurs composants de sécurité visés à l’article 73, paragraphe 10 : dans ce cas, prévenez l’autorité nationale désignée du lieu de l’incident."""),
}


def topic(question: str) -> str | None:
    q = fold(question)
    if len(q) > 160 or q.count("?") > 1 or re.search(
            r"\d|;|\b(?:we|our|my|nous|notre|si|if|unless|also|except|sauf|but|mais|and (?:what|when|how)|et (?:que|quand|comment))\b", q):
        return None
    if re.search(r"ai act|reglement (?:sur l.ia|ia)", q) and re.search(r"gdpr|rgpd", q):
        return None
    if ("decision" in q and "automat" in q and re.search(r"refus|right not to|droit de ne pas", q)
            and not re.search(r"controller|responsable|processor|employer|employeur|ai act|r[eè]glement ia|why|pourquoi|how|comment", q)):
        return "effects"
    if (re.search(r"contrac|agreement|contrat", q) and re.search(r"processor|sous.traitant", q)
            and re.search(r"controller|responsable|gdpr|rgpd", q) and not re.search(r"sub.processor|subprocessor|ult[eé]rieur", q)
            and re.search(r"what (?:must|should).*?(?:include|contain|cover)|que doit (?:prevoir|contenir)|quelles clauses", q)):
        return "contract"
    if (re.search(r"serious incident|incident grave", q) and re.search(r"high.risk|haut risque", q)
            and re.search(r"provider|fournisseur", q) and re.search(r"when|deadline|how soon|quand|delai", q)
            and not re.search(r"death|deces|mort|infrastructure|widespread|grande ampleur|device|dispositif", q)):
        return "incident"
    return None


def draft(question: str, lang: str, by_id: dict) -> tuple[list[Hit], dict] | None:
    key = topic(question)
    if not key:
        return None
    ref, paragraphs, en, fr = _RULES[key]
    chunks = [c for c in by_id.values() if c["lang"] == lang and (
        (c.get("article_ref") == ref and c.get("paragraph") in paragraphs) or
        (key == "incident" and c.get("article_ref") == "AI Act Art. 3" and "49)" in c["text"] and "infrastructure" in c["text"]))]
    fingerprint = hashlib.sha256("\n".join(sorted(c["text"] for c in chunks)).encode()).hexdigest()[:20]
    if fingerprint != (fr if lang == "fr" else en):
        return None
    cites = []
    for i, c in enumerate(chunks, 1):
        quote = c["text"]
        if c["article_ref"] == "AI Act Art. 3":
            quote = quote[quote.index("49)"):].split("50)")[0].rstrip(" (")
        cites.append({"source": f"S{i}", "quote": quote})
    return [Hit(c, 1.0) for c in chunks], {"answer": _DRAFTS[key][int(lang == "fr")], "citations": cites}
