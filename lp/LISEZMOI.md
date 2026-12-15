# « Les prochains shows » — landing page BtB Accor Arena (Delight)

## Fonctionnement
- La landing page contient un bloc HTML (`bloc_prochains_shows.html`) qui lit, à chaque affichage,
  https://parisentertainmentcompany.github.io/lp-accor/lp-accor.json et n'affiche que les dates à venir (heure de Paris).
- Ce flux est reconstruit 2 fois par jour (5 h 15 et 13 h 15) par `.github/workflows/lp-accor.yml`, à partir de l'API
  publique d'accorarena.com (spectacles publiés, non annulés). Rien ne dépend d'un ordinateur ni d'une personne.

## Comment un spectacle reçoit sa catégorie (par ordre de priorité)
1. **Classement humain** : `lp/lp_genres_accor.json`, section `noms` (`"Titre sur le site": "Catégorie"`). Il l'emporte toujours.
2. **Mémoire** `lp/categories_auto.json` (écrite par le script) : un spectacle déjà vu garde sa catégorie, elle ne change pas toute seule.
3. **Nouveau spectacle** :
   - règle sûre d'après le sous-genre du site (Rap → Rap/RnB, Metal → Rock/Metal, Variété et chanson française → Variété FR,
     reggae/antilles → Urbain moderne, MMA, NBA ; sport, humour, classique, électro → Autres) ;
   - sous-genre ambigu (POP ROCK FOLK, VARIETE INTERNATIONALE, RNB…) : proposition de Claude **si** le secret
     `ANTHROPIC_API_KEY` est défini dans le dépôt (Settings > Secrets and variables > Actions) ; sinon « Autres »,
     visible dans l'onglet « Tous » mais pas dans un onglet de catégorie.
4. Tout ce qui n'est pas classé par un humain est listé dans le ticket **« Spectacles à valider »** (onglet Issues) et dans `a_classer` du flux.

## Valider ou corriger une catégorie (sans outil particulier)
Sur GitHub : `lp/lp_genres_accor.json` > crayon > ajouter une ligne dans `noms` > « Commit changes ». Pris en compte à la mise à jour suivante
(ou tout de suite : onglet Actions > « Flux LP Accor Arena » > Run workflow). Catégories : Pop Stars, Rock/Metal, Urbain moderne,
Rap/RnB, Variété FR, Légendes, Sport NBA, MMA.

## Alertes (onglet Issues ; activer « Watch » sur le dépôt pour recevoir les e-mails)
- « Spectacles à valider » : s'ouvre, se met à jour et se ferme tout seul.
- « Mise à jour du flux en échec » : s'ouvre si la mise à jour échoue (API du site modifiée, moins de 10 spectacles trouvés). La page garde la dernière version du flux.

## Entretien
- GitHub désactive les mises à jour planifiées d'un dépôt public sans activité depuis 60 jours : le flux écrit un commit à chaque changement, ce qui compte comme activité. Si la mise à jour s'arrête, onglet Actions > réactiver.
- Les catégories sans spectacle à venir (ex. MMA) n'affichent pas de bouton.
