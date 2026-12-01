# Annonces des promotions Ikariam

Petit script qui lit le flux RSS officiel de la section française **~Informations~** du forum Ikariam, filtre les promotions et les événements, et peut les poster dans un salon Discord via un webhook.

Rien n'est envoyé tant que tu n'ajoutes pas `--send` et une URL de webhook.

## Pourquoi ce script, et pas seulement MonitoRSS / IFTTT ?

La source la plus fiable est :

`https://forum.ikariam.gameforge.com/forum/board-feed/113/`

C'est le RSS public de [~Informations~](https://forum.ikariam.gameforge.com/forum/board/113-informations/). Il est lisible sans compte, au format RSS 2.0.

Attention : côté français, les remises boutique sont presque toutes postées **dans un seul fil** :

[Remises, offres et promotions Ikariam !](https://forum.ikariam.gameforge.com/forum/thread/111466-remises-offres-et-promotions-ikariam/)

Quand Maeve (équipe Ikariam FR) ajoute une nouvelle promo, le flux met à jour **le même item** (même titre, même lien, même GUID). Seuls la date et le texte changent. Les relais RSS habituels (MonitoRSS, IFTTT, Zapier, etc.) se basent souvent sur le GUID : ils annonceraient la première fois, puis ignoreraient les mises à jour suivantes. Les Happy Day sont gérés de la même façon, dans le fil [Happy Day !](https://forum.ikariam.gameforge.com/forum/thread/111679-happy-day/).

Ce script compare aussi la date et une empreinte du texte, donc une nouvelle promo dans un fil déjà connu est bien détectée.

## Utilisation en local

```bash
cd ikariam-promos
python3 check_promos.py
```

La première exécution enregistre les annonces déjà présentes dans `seen.json` et n'envoie rien. Les suivantes n'affichent que les nouveautés.

Pour publier dans Discord, une fois le webhook créé :

```bash
export DISCORD_WEBHOOK_URL="(URL du webhook, à ne pas commiter)"
python3 check_promos.py --send
```

Sans `--send`, le script reste en lecture seule, même si le webhook est défini.

## Hébergement

Le bot tourne sur GitHub Actions, toutes les 2 heures, depuis un dépôt privé. L'historique `seen.json` est versionné dans le dépôt : après chaque passage, le workflow le recommit s'il a changé, pour ne jamais renvoyer une annonce déjà vue.

Pour arrêter le bot : sur GitHub, onglet Actions → *Surveiller les promos Ikariam* → *Disable workflow* (ou `gh workflow disable "Surveiller les promos Ikariam"`).

## Ce dont tu as besoin

- L'URL d'un webhook Discord, enregistrée en secret GitHub Actions (`DISCORD_WEBHOOK_URL`), jamais dans le code.
- Rien d'autre : pas de compte forum, pas de bot Discord à inviter, pas de dépendance Python.

## Filtres

Le script retient :

- les mises à jour des fils 111466 (promos boutique) et 111679 (Happy Day) ;
- les nouveaux sujets dont le titre parle de promo, remise, offre, Happy Day, Ambroisie ou événement (Roue des dieux, Piège en haute mer, etc.) ;
- les textes qui annoncent clairement une mise en promotion, un cashback ou un bonus d'Ambroisie.

Les maintenances, ouvertures de serveur et notes de version sont ignorées.

## Fichiers

- `check_promos.py` : script (bibliothèque standard uniquement).
- `seen.json` : historique des annonces déjà vues, commité dans le dépôt.
- `.github/workflows/promos.yml` : exécution toutes les 2 heures, plus un déclenchement manuel.
