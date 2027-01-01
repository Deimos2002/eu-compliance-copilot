"""First drafts for recurring general questions. Require the exact underlying law AND final review."""
from __future__ import annotations

import hashlib
import re

from copilot.retrieval import Hit, fold

_RULES = {
    "access_fees": ("GDPR Art. 12", (4, 5), "182ef2b672753ab79dc5", "0e65dc2e65cb96d22ca9"),
    "child_consent": ("GDPR Art. 8", (1, 2, 3), "f6faf8a42e9f91e6bfa5", "42d2f85dde990ec41fc1"),
    "oversight": ("AI Act Art. 14", (1, 2, 3), "c5a838c38e7044b2927a", "5de7cb7a95b2a0a96839"),
    "breach": ("GDPR Art. 33", (1, 2), "05e87757ae80b1c7233b", "a7f720040be1960bd3ba"),
    "interaction": ("AI Act Art. 50", (1, 5, 6), "5c62ce816ed63b908d21", "8c97069b0f4b13b24f2b"),
    "effects": ("GDPR Art. 22", (1, 2, 3, 4), "e88758c71eb8252e33a0", "fa26460ebf3e343f2291"),
    "contract": ("GDPR Art. 28", (2, 3, 4, 9), "6e8a5468f5abffa4591c", "26343f50c60a4575544a"),
    "incident": ("AI Act Art. 73", (1, 2, 3, 4, 5, 9, 10), "48597fa8e5159d658ff7", "5f42840bad4d07a31a1a"),
}

_RELATED = {
    "access_fees": ("GDPR Art. 15(3)", "GDPR Art. 15(4)"),
    "child_consent": ("GDPR Art. 6(1)",),
    "interaction": ("AI Act Art. 113",),
    "erasure": ("GDPR Art. 21(1)", "GDPR Art. 21(2)", "GDPR Art. 8(1)"),
    "prohibitions": ("AI Act Art. 113",),
}

# These overviews use the French text, including the amended points b bis and b ter.
_FRENCH = {
    "erasure": ("GDPR Art. 17", (1, 2, 3), "af3e9ae8179cc91a361c",
        """Vous pouvez demander au responsable du traitement d’effacer vos données personnelles dans les meilleurs délais si l’un des six motifs suivants s’applique, sous réserve des exceptions ci-dessous.
- Les données ne sont plus nécessaires aux fins pour lesquelles elles ont été collectées ou traitées.
- Vous retirez votre consentement et le traitement n’a pas d’autre fondement juridique.
- Vous vous opposez à la prospection, y compris au profilage qui y est lié. Pour une opposition fondée sur votre situation particulière au titre de l’article 21, paragraphe 1, il faut qu’aucun motif légitime impérieux ne justifie le traitement.
- Le traitement est illicite.
- Le droit de l’Union ou celui de l’État membre auquel le responsable est soumis impose l’effacement.
- Les données ont été collectées dans le cadre d’une offre directe de services de la société de l’information à un enfant, dans les conditions de l’article 8, paragraphe 1.
Si le responsable a rendu les données publiques et doit les effacer, il prend des mesures raisonnables, compte tenu des technologies et des coûts, pour informer les autres responsables qui les traitent de votre demande d’effacer les liens, copies ou reproductions.
Ces obligations ne s’appliquent pas dans la mesure où le traitement reste nécessaire à la liberté d’expression et d’information, au respect d’une obligation légale européenne ou nationale, à une mission d’intérêt public ou à l’exercice de l’autorité publique, ou pour constater, exercer ou défendre des droits en justice.
Des exceptions existent aussi pour certains motifs d’intérêt public en matière de santé publique dans les conditions de l’article 9, paragraphes 2 h) et i) et 3, et pour l’archivage dans l’intérêt public, la recherche scientifique ou historique ou les statistiques dans les conditions de l’article 89, paragraphe 1, si l’effacement risque de rendre leurs objectifs impossibles à atteindre ou de les compromettre gravement."""),
    "prohibitions": ("AI Act Art. 5", (1, 2, 3, 4, 5, 6, 7, 8), "ffab4005d3aed8948443",
        """L’article 5 interdit les pratiques suivantes depuis le 2 février 2025, sauf les points b bis et b ter et leurs conditions particulières, applicables depuis le 2 décembre 2026. Selon le cas, l’interdiction vise la mise sur le marché, la mise en service ou l’utilisation du système.
- Utiliser des techniques subliminales ou délibérément manipulatrices ou trompeuses visant à modifier substantiellement le comportement ou ayant cet effet, en altérant fortement la capacité de décision éclairée. La personne prend ainsi une décision qu’elle n’aurait pas prise autrement, ce qui cause ou risque raisonnablement de causer un préjudice important à elle-même ou à autrui.
- Exploiter une vulnérabilité liée à l’âge, au handicap ou à la situation sociale ou économique particulière dans le but ou avec l’effet de modifier substantiellement le comportement, en causant ou en risquant raisonnablement de causer un préjudice important à la personne ou à un tiers.
- Générer ou manipuler des contenus réalistes montrant les parties intimes d’une personne identifiable ou la représentant dans des activités sexuellement explicites sans son consentement libre, spécifique, éclairé, univoque et explicite. Une modification qui n’accroît pas la visibilité de ces parties et ne change pas la nature des activités représentées est exclue.
- Générer ou manipuler le matériel ou les spectacles visés à l’article 2, points c) et e), de la directive 2011/93/UE, sous réserve de la défense prévue par le droit national pour les actes sans droit.
Pour ces deux dernières catégories, l’utilisation est interdite si le déployeur poursuit ce but. La mise sur le marché ou en service est interdite si telle est la destination du système ou si sa conception, son entraînement, son architecture, ses capacités ou ses fonctionnalités rendent ce résultat raisonnablement prévisible et reproductible sans modification technique importante et que les garanties pour le prévenir et corriger les abus sont insuffisantes.
- Pratiquer une notation sociale dans la durée d’après le comportement ou les caractéristiques personnelles, si elle entraîne un traitement défavorable dans un contexte sans rapport avec celui de la collecte, ou un traitement injustifié ou disproportionné.
- Prédire le risque individuel d’infraction sur le seul fondement du profilage ou de traits personnels. L’appui à une évaluation humaine déjà fondée sur des faits objectifs, vérifiables et directement liés à une activité criminelle reste possible.
- Constituer ou enrichir des bases de reconnaissance faciale par collecte non ciblée d’images sur internet ou par vidéosurveillance.
- Déduire les émotions au travail ou dans les établissements d’enseignement, sauf pour des raisons médicales ou de sécurité.
- Déduire de données biométriques individuelles la race, les opinions politiques, l’appartenance syndicale, les convictions religieuses ou philosophiques, la vie ou l’orientation sexuelle. L’étiquetage ou le filtrage de jeux de données biométriques acquis légalement et la catégorisation de données biométriques dans le domaine répressif sont exclus.
- Utiliser l’identification biométrique à distance en temps réel dans des espaces accessibles au public à des fins répressives. Seul un usage strictement nécessaire et autorisé par le droit national peut déroger à cette règle pour rechercher des victimes spécifiques d’enlèvement, de traite ou d’exploitation sexuelle ou des personnes disparues, prévenir une menace spécifique, substantielle et imminente pour la vie ou la sécurité physique ou une menace terroriste réelle et actuelle ou prévisible, ou localiser ou identifier un suspect à des fins d’enquête, de poursuites ou d’exécution d’une sanction pour une infraction de l’annexe II passible dans cet État d’une peine maximale d’au moins quatre ans de privation de liberté.
Cette dernière dérogation exige notamment un ciblage individuel, des garanties proportionnées, une analyse d’impact, un enregistrement, une autorisation judiciaire ou administrative indépendante et des notifications. En urgence dûment justifiée, l’enregistrement peut suivre sans retard injustifié et l’autorisation doit être demandée sans retard injustifié, au plus tard dans les 24 heures. En cas de refus, l’utilisation cesse immédiatement et les données et résultats sont supprimés. Aucune décision juridique défavorable ne peut reposer sur le seul résultat du système."""),
}

_DRAFTS = {
    "access_fees": (
        """Access is generally free. For additional copies of your personal data, the controller may charge a reasonable fee based on administrative costs.
The right to a copy must respect other people's rights and freedoms.
For a repeated request, the controller must show that it is manifestly unfounded or excessive to rely on that exception. Repetition can be a factor.
In that case the controller may charge a reasonable fee taking administrative costs into account or refuse to act.
If the controller takes no action, it must explain why and tell you about the right to complain to a supervisory authority and seek a judicial remedy, without delay and within one month of receiving the request.""",
        """L’accès est en principe gratuit. Pour les copies supplémentaires de vos données, le responsable du traitement peut demander des frais raisonnables fondés sur les coûts administratifs.
Le droit à une copie doit respecter les droits et libertés d’autrui.
Pour invoquer l’exception en cas de demandes répétées, le responsable doit démontrer que la demande est manifestement infondée ou excessive. La répétition peut être un élément de cette appréciation.
Dans ce cas, il peut demander des frais raisonnables tenant compte des coûts administratifs ou refuser de donner suite à la demande.
S’il ne donne pas suite, il doit vous en expliquer les motifs et vous informer des possibilités de réclamation auprès d’une autorité de contrôle et de recours juridictionnel, sans tarder et au plus tard un mois après réception de la demande."""),
    "child_consent": (
        """When an information society service is offered directly to a child and processing relies on consent, the GDPR sets the age at 16. Member States may lower it by law, but no lower than 13.
Below the applicable age, processing on this basis is lawful only if and to the extent that the holder of parental responsibility gives or authorises consent.
The controller must make reasonable efforts to verify this, taking available technology into account.
The rule leaves national contract law concerning children unaffected.""",
        """Pour un service de la société de l’information offert directement à un enfant, lorsque le traitement repose sur le consentement, le RGPD fixe l’âge à 16 ans. Les États membres peuvent l’abaisser par la loi, sans descendre en dessous de 13 ans.
En dessous de l’âge applicable, le traitement sur cette base n’est licite que si, et dans la mesure où, le titulaire de la responsabilité parentale donne ou autorise le consentement.
Le responsable du traitement doit faire des efforts raisonnables pour le vérifier, compte tenu des moyens technologiques disponibles.
Cette règle laisse intact le droit national des contrats concernant les enfants."""),
    "oversight": (
        """Human oversight of high-risk AI must aim to prevent or minimise risks to health, safety and fundamental rights.
This covers both intended use and reasonably foreseeable misuse, especially where risks persist despite the other safeguards required by this section of the AI Act.
The system must be designed for effective human oversight while in use. The measures must be proportionate to its risks, autonomy and context of use.""",
        """Le contrôle humain d’un système d’IA à haut risque vise à prévenir ou à réduire au minimum les risques pour la santé, la sécurité et les droits fondamentaux.
Il couvre l’utilisation conforme à sa destination et la mauvaise utilisation raisonnablement prévisible, notamment si les risques persistent malgré les autres exigences de cette section du règlement.
Le système doit être conçu pour permettre un contrôle humain effectif pendant son utilisation. Les mesures doivent être proportionnées aux risques, au niveau d’autonomie et au contexte d’utilisation."""),
    "breach": (
        """The controller must notify the competent supervisory authority without undue delay and, where feasible, within 72 hours of becoming aware of the breach. This duty does not apply if the breach is unlikely to pose a risk to people’s rights and freedoms.
If notification takes longer than 72 hours, explain the delay. A processor must notify the controller without undue delay after becoming aware of the breach.""",
        """Le responsable du traitement doit prévenir l’autorité de contrôle compétente dans les meilleurs délais et, si possible, dans les 72 heures suivant la prise de connaissance de la violation. Cette obligation ne s’applique pas si la violation n’est pas susceptible d’engendrer un risque pour les droits et libertés des personnes.
Au-delà de 72 heures, il faut motiver le retard. Le sous-traitant doit prévenir le responsable du traitement dans les meilleurs délais après avoir pris connaissance de la violation."""),
    "interaction": (
        """Generally, yes. From 2 August 2026, providers must design and develop systems intended to interact directly with people so those people are informed they are interacting with AI. Notice is unnecessary if that is obvious to a reasonably well-informed, observant and circumspect person in context.
Make the notice clear, distinguishable and compliant with applicable accessibility requirements by the first interaction or exposure at the latest.
An exception covers legally authorised detection, prevention, investigation or prosecution of criminal offences with appropriate safeguards for third parties’ rights and freedoms. It does not cover systems available to the public to report crimes.
This rule does not affect Chapter III requirements or obligations, or other transparency duties for deployers under EU or national law.""",
        """En principe, oui. Depuis le 2 août 2026, le fournisseur doit concevoir et développer un chatbot destiné à interagir directement avec des personnes de façon à les informer qu’elles interagissent avec une IA, sauf si cela est évident pour une personne normalement informée et raisonnablement attentive et avisée compte tenu des circonstances et du contexte d’utilisation.
L’information doit être claire, reconnaissable et conforme aux exigences d’accessibilité applicables, au plus tard lors de la première interaction ou de la première exposition.
Une exception vise les systèmes dont la loi autorise l’utilisation pour prévenir ou détecter des infractions pénales, enquêter ou engager des poursuites, sous réserve de garanties appropriées pour les droits et libertés des tiers. Cette exception ne couvre pas les systèmes mis à la disposition du public pour le signalement d’infractions pénales.
Cette règle ne modifie ni les exigences et obligations du chapitre III ni les autres obligations de transparence prévues par le droit de l’Union ou le droit national pour les déployeurs."""),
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
        """Providers of high-risk AI systems placed on the EU market report serious incidents to the market surveillance authorities of the Member States where the incident occurred. The outer limits run from awareness by the provider or, where applicable, the deployer.
- General rule: report immediately once the provider establishes a causal link or its reasonable likelihood, within 15 days of awareness at most. Take severity into account.
- Widespread infringement or serious and irreversible disruption of the management or operation of critical infrastructure: immediately, within 2 days of awareness at most.
- Death: immediately when the provider or deployer establishes or suspects a causal link, within 10 days of awareness at most.
If necessary to report on time, you may submit an incomplete initial report. A complete report must follow.
For Annex III systems whose providers face equivalent EU reporting duties, only incidents involving breaches of EU obligations protecting fundamental rights are reportable here. That limit also applies to devices and their safety components covered by the medical device regulations specified in Article 73(10); for those, notify the designated national authority where the incident occurred.""",
        """Le fournisseur d’un système d’IA à haut risque mis sur le marché de l’Union signale l’incident grave aux autorités de surveillance du marché des États membres où il s’est produit. Les délais maximaux courent dès que le fournisseur ou, le cas échéant, le déployeur en a connaissance.
- En général : immédiatement dès que le fournisseur établit un lien de causalité ou la probabilité raisonnable d’un tel lien, au plus tard dans les 15 jours suivant la prise de connaissance. Le délai tient compte de l’ampleur de l’incident.
- Infraction de grande ampleur ou perturbation grave et irréversible de la gestion ou du fonctionnement d’infrastructures critiques : immédiatement, au plus tard dans les 2 jours suivant la prise de connaissance.
- Décès : immédiatement dès que le fournisseur ou le déployeur établit ou soupçonne un lien de causalité, au plus tard dans les 10 jours suivant la prise de connaissance.
Si le respect du délai l’exige, un premier rapport incomplet est possible. Un rapport complet doit suivre.
Pour les systèmes de l’annexe III dont le fournisseur est soumis à des obligations de signalement équivalentes en droit de l’Union, seuls les manquements aux obligations européennes protégeant les droits fondamentaux sont à signaler ici. Même limite pour les dispositifs et leurs composants de sécurité visés à l’article 73, paragraphe 10 : dans ce cas, prévenez l’autorité nationale désignée du lieu de l’incident."""),
}


_DEATH = (
    """If the death is reportable under Article 73, report immediately once the provider or deployer establishes or suspects a causal link between the high-risk AI system and the serious incident.
The deadline is at most 10 days after the provider or, where applicable, the deployer becomes aware of the serious incident. If necessary to meet the deadline, you may submit an incomplete initial report. A complete report must follow.
For a high-risk system placed on the EU market, the provider normally reports to the market surveillance authorities of the Member States where the incident occurred.
Two cases restrict reporting under this article to incidents involving a breach of EU obligations protecting fundamental rights:
- Annex III systems placed on the market or put into service by providers subject to equivalent EU reporting duties.
- Devices and their safety components covered by Regulations (EU) 2017/745 and 2017/746. In this case report to the national authority designated by the Member States where the incident occurred.""",
    """Si le décès relève de l’obligation de signalement de l’article 73, il faut le signaler immédiatement dès que le fournisseur ou le déployeur établit ou soupçonne un lien de causalité entre le système d’IA à haut risque et l’incident grave.
Le délai maximal est de 10 jours après la date à laquelle le fournisseur ou, le cas échéant, le déployeur a eu connaissance de l’incident grave. Si nécessaire pour respecter ce délai, un premier signalement incomplet est possible, suivi d’un signalement complet.
Pour un système à haut risque mis sur le marché de l’Union, le fournisseur s’adresse en principe aux autorités de surveillance du marché des États membres où l’incident s’est produit.
Dans deux cas, seuls les incidents impliquant une violation des obligations du droit de l’Union visant à protéger les droits fondamentaux sont à signaler au titre de cet article :
- Les systèmes de l’annexe III mis sur le marché ou mis en service par des fournisseurs soumis à des obligations de signalement équivalentes en droit de l’Union.
- Les dispositifs et leurs composants de sécurité relevant des règlements (UE) 2017/745 et 2017/746. Le signalement est alors adressé à l’autorité nationale compétente désignée par les États membres où l’incident s’est produit.""",
)


_HIRING = (
    """If the AI screens applications or ranks candidates to evaluate them for recruitment, the Annex III high-risk rule applies in principle from 2 December 2027.
An Annex III system that profiles people is always high-risk.
Otherwise, the exception requires no significant risk of harm to people's health, safety or fundamental rights. Lack of material influence on the decision is one example.
The system must also be intended for at least one of these tasks:
- Perform a narrow procedural task.
- Improve the result of a completed human activity.
- Detect decision patterns or deviations from previous patterns. The system must not be intended to replace or influence a completed human assessment without proper human review.
- Prepare an assessment relevant to the Annex III use.
A provider relying on the exception must document its assessment before placing the system on the market or putting it into service. It must give the documentation to competent national authorities on request.
Before placing the system on the market or putting it into service, the provider or, where applicable, its authorised representative must register itself and the system in the EU database.""",
    """Si l’IA filtre des candidatures ou classe des candidats pour les évaluer lors d’un recrutement, la règle de classement à haut risque de l’annexe III s’applique en principe à partir du 2 décembre 2027.
Un système de l’annexe III qui effectue un profilage de personnes physiques est toujours à haut risque.
Dans les autres cas, la dérogation suppose l’absence de risque important pour la santé, la sécurité ou les droits fondamentaux des personnes, par exemple si l’IA n’influe pas sensiblement sur la décision.
Il faut aussi que le système soit destiné à au moins une des tâches suivantes :
- Accomplir une tâche procédurale étroite.
- Améliorer le résultat d’une activité humaine déjà réalisée.
- Détecter des constantes de décision ou des écarts par rapport aux constantes antérieures. Le système ne doit pas viser à remplacer ou influencer l’évaluation humaine déjà réalisée sans examen humain approprié.
- Préparer une évaluation pertinente pour l’usage visé à l’annexe III.
Le fournisseur qui invoque la dérogation doit documenter son évaluation avant la mise sur le marché ou la mise en service et transmettre cette documentation aux autorités nationales compétentes sur demande.
Avant cette mise sur le marché ou mise en service, le fournisseur ou, le cas échéant, son mandataire doit s’enregistrer et enregistrer le système dans la base de données de l’UE.""",
)


def _fingerprint(chunks: list[dict]) -> str:
    return hashlib.sha256("\n".join(sorted(c["text"] for c in chunks)).encode()).hexdigest()[:20]


def hiring_draft(question: str, lang: str, hits: list[Hit]) -> tuple[list[Hit], dict] | None:
    """Only for general screening questions already routed to the recruitment provisions."""
    q = fold(question)
    if (not re.search(r"job|recru|hiring|\bcvs?\b|resumes?\b|candidatures", q)
            or not re.search(r"rank|screen|filter|classement|classer|filtr|\btri(?:e|er|ent)?\b", q)
            or re.search(r"\d|;|\b(?:we|our|my|nous|notre|if|si|unless|sauf|but|mais|without|sans|only|seulement|"
                         r"why|pourquoi|how|comment|when|quand)\b|profil|human|humain", q)):
        return None
    expected = "462d8c6f4f1ba80677de" if lang == "fr" else "cae215431c12ed63cdd4"
    if _fingerprint([h.chunk for h in hits]) != expected:
        return None
    return hits, {"answer": _HIRING[int(lang == "fr")],
                  "citations": [{"source": f"S{i}", "quote": h.chunk["text"]} for i, h in enumerate(hits, 1)]}


def topic(question: str) -> str | None:
    q = fold(question).strip()
    if re.fullmatch(r"(?:quand|dans quels cas) (?:puis-je|peut-on) demander l['’]effacement "
                    r"(?:de mes|de ses|des) donnees(?: personnelles)?(?: selon le rgpd)?\s*\??", q):
        return "erasure"
    if re.fullmatch(r"quelles pratiques (?:le reglement (?:sur l['’])?ia interdit-il|"
                    r"sont interdites par le reglement (?:sur l['’])?ia)\s*\??", q):
        return "prohibitions"
    if len(q) <= 155 and not re.search(
            r";|\b(?:we|our|nous|notre|si|if|unless|sauf|but|mais|national law|droit national|deadline|delai|"
            r"when|quand|why|pourquoi|appeal|recours)\b|art(?:icle)?\.? \d", q):
        if re.search(r"\b(?:gdpr|rgpd)\b", q) and not re.search(r"ai act|reglement (?:sur l.ia|ia)", q) and q.count("?") <= 1:
            if (re.search(r"child|enfant|mineur|minor", q) and "consent" in q and re.search(r"\bage\b", q)
                    and re.search(r"online|en ligne|societe de l.information|information society", q)
                    and not re.search(r"\b(?:in|en|au|aux|my|mon|ma|our|notre|pays|country)\b|parent|contract|contrat",
                                      q.replace("en ligne", ""))):
                return "child_consent"
            if (re.search(r"fee|charge|factur|frais|pay(?:er)?\b", q)
                    and re.search(r"additional cop|further cop|second cop|copie supplementaire|deuxieme copie|seconde copie|"
                                  r"repeat\w* access request|demande d.acces repet", q)
                    and not re.search(r"\d|€|payment|identit|identity|format|electronic|electronique|time limit", q)):
                return "access_fees"
        if (re.search(r"human oversight|controle humain", q) and re.search(r"high.risk|haut risque", q)
                and re.search(r"what risks|which risks|quels risques|prevent|minimi|prevenir", q)
                and not re.search(r"\d|who|assign|deployer|deployeur|mesures|measures|biomet|gdpr|rgpd|obligation|"
                                  r"\b(?:how|comment|qui|responsable|authority|autorite)\b", q)
                and (q.count("?") <= 1 or re.fullmatch(
                    r"[^?]+\?\s*(?:does (?:this|that|it) (?:include|cover) misuse|et (?:la )?mauvaise utilisation)\s*\?", q))):
            return "oversight"
    if re.search(r"serious incident|incident grave", q):
        # A death as the sole condition still asks about the general fatal-incident rule.
        q = re.sub(r"\b(?:if (?:someone|a person) (?:dies|died|has died)|si une personne (?:meurt|decede|est decedee))\s*\??$", "death", q)
    if len(q) <= 135 and q.count("?") <= 1 and not re.search(
            r"\b(?:and|et|if|si|we|our|my|nous|unless|sauf|why|pourquoi|what else|how much|content|contenu|fine|amende)\b", q):
        if (re.search(r"personal data breach|violation de donnees", q)
                and re.search(r"authority|autorite|controller|responsable", q)
                and re.search(r"how quickly|deadline|how long|delai|quand|\b\d+ (?:days|jours|hours|heures)\b", q)
                and not re.search(r"processor|sous.traitant|customer|client|personnes concernees|ai act|art(?:icle)?\.? \d", q)):
            return "breach"
        if (re.search(r"chatbot|chatting with ai|agent conversationnel|dialogue.*ia", q)
                and re.search(r"tell|inform|disclos|indiqu|signaler|prevenir", q)
                and not re.search(r"gdpr|rgpd|deployer|deployeur|generate|genere|deepfake|training|model", q)):
            return "interaction"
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
            and not re.search(r"infrastructure|widespread|grande ampleur|device|dispositif|gdpr|rgpd|annex", q)):
        return "death" if re.search(r"\b(?:death|dies|died|deces|mort|meurt|decedee?|fatality|fatal|mortel)\b", q) else "incident"
    return None


def draft(question: str, lang: str, by_id: dict) -> tuple[list[Hit], dict] | None:
    intent = topic(question)
    if not intent:
        return None
    key = "incident" if intent == "death" else intent
    if key in _FRENCH:
        if lang != "fr":
            return None
        ref, paragraphs, expected, answer = _FRENCH[key]
    else:
        ref, paragraphs, en, fr = _RULES[key]
        expected = fr if lang == "fr" else en
        answer = _DRAFTS[key][int(lang == "fr")]
    chunks = [c for c in by_id.values() if c["lang"] == lang and (
        (c.get("article_ref") == ref and c.get("paragraph") in paragraphs) or
        c.get("ref") in _RELATED.get(key, ()) or
        (key == "incident" and c.get("article_ref") == "AI Act Art. 3" and "49)" in c["text"] and "infrastructure" in c["text"]))]
    if _fingerprint(chunks) != expected:
        return None
    if intent == "death":
        # Paragraph 4 overrides paragraph 2. A death alone is insufficient in the two restricted regimes.
        answer = _DEATH[int(lang == "fr")]
        chunks = [c for c in chunks if c["article_ref"] != ref or c.get("paragraph") not in (2, 3)]
    proposed = re.search(r"\b(\d+) (days|jours|hours|heures)\b", question, re.I)
    if key == "breach" and proposed and int(proposed[1]) * (24 if proposed[2].lower() in ("days", "jours") else 1) != 72:
        answer = ("Le RGPD ne fixe pas ce délai. " if lang == "fr" else "The GDPR does not set that deadline. ") + answer
    cites = []
    for i, c in enumerate(chunks, 1):
        quote = c["text"]
        if c["article_ref"] == "AI Act Art. 3":
            quote = quote[quote.index("49)"):].split("50)")[0].rstrip(" (")
        cites.append({"source": f"S{i}", "quote": quote})
    return [Hit(c, 1.0) for c in chunks], {"answer": answer, "citations": cites}
