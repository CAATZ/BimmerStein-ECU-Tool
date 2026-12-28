<p align="center"><img src="../../assets/bimmerstein_ecu_tool.png" alt="BimmerStein ECU Tool" width="160"></p>

<h1 align="center">BimmerStein ECU Tool</h1>

<p align="center"><strong>Programmation et diagnostic des calculateurs BMW MS41, MS42 et MS43</strong></p>

<p align="center">
<a href="https://github.com/CAATZ/BimmerStein-ECU-Tool/releases">Versions pour Windows</a> ·
<a href="../../manual/fr-FR/USER_MANUAL.md">Manuel d’utilisation</a> ·
<a href="https://github.com/CAATZ/BimmerStein-ECU-Tool/issues">Signaler un problème ou transmettre un avis</a> ·
<a href="#remerciements">Remerciements</a>
</p>

<p align="center">
<code>Windows x64 / x86</code> · <code>MS41 / MS42 / MS43</code> · <code>GPL-3.0-only</code>
</p>

## Aperçu

BimmerStein ECU Tool regroupe la programmation, le diagnostic, la calibration et la récupération des calculateurs BMW Siemens **MS41, MS42 et MS43** dans une seule application Windows. Elle prend en charge le travail avec un calculateur connecté et le travail hors ligne avec des images, des sauvegardes et des journaux enregistrés.

- **Lecture et écriture des fichiers du calculateur :** ROM complètes et zones de calibration, avec vérification et correction des sommes de contrôle. Une sauvegarde et une vérification par relecture sont proposées en option.
- **Transferts rapides et récupération :** DS2 d’origine, agents temporaires en RAM pour MS42/MS43 et Soft-BSL pour MS41. Un mode de repli est disponible avant l’effacement, ainsi qu’une procédure de récupération en cas d’interruption de l’écriture.
- **Diagnostic :** identification du calculateur, explication des défauts en termes clairs, données figées lorsqu’elles sont disponibles, tests d’actionneurs, adaptations et suivi de l’irrégularité de rotation par cylindre.
- **Données en direct :** canaux sélectionnables, graphiques, jauges et enregistrement CSV ; les journaux enregistrés s'ouvrent dans le même visualiseur, avec des panneaux ajustables et des préférences d'affichage.
- **Identité et stockage du calculateur:** VIN et historique de programmation, informations de couplage, sauvegardes de mémoire, comparaisons et modification des champs stockés pris en charge.
- **Configuration et codage du calculateur:** contrôles spécifiques à chaque famille et conversion guidée pour les profils de véhicules pris en charge, avec vérification avant l'écriture. Le codage reste très expérimental.
- **Outils de calibration hors ligne :** Analyse ROM avec définitions gérées par l'utilisateur, comparaisons de fichiers, extraction de calibration et une bibliothèque Bins pour organiser les lectures, les importations et les images préparées.
- **Correctifs MS41.** Identifiez les versions installées, configurez les fonctions disponibles et préparez des images avec contrôle des dépendances, des chevauchements et des sommes de contrôle.
- **Listes XDF communautaires.** Importez votre propre liste MS42/MS43, configurez les correctifs et conservez les données de restauration. Les listes sont distribuées séparément.
- **Récupération MS41.** Installation guidée de Soft-BSL et démarrage matériel pour les mémoires flash Intel et AMD/JEDEC compatibles.

Les fonctionnalités disponibles dépendent de la famille de calculateurs, du firmware, de la mémoire flash et du module du véhicule. Le [manuel utilisateur](../../manual/fr-FR/USER_MANUAL.md) explique les flux de travail individuels ; le [guide MS42/MS43](MS42_MS43.md) indique la couverture des révisions et les limites actuelles.

### Bêta 23

**Version 0.1.0b23** · 28 décembre 2026

Le diagnostic MS41 distingue les deux mémoires de défauts et contrôle les corrections de richesse après réinitialisation. Sur les calculateurs à deux banques compatibles, vous pouvez restaurer la banque de travail depuis Golden TOP.

Le [guide rapide de la coupure d’allumage V33 et du Launch Control V30](MS41_LIMITERS.md) explique la coupure progressive, l’avance, les corrections d’injection et les seuils de température. Dans Données en temps réel, choisissez **Limiteur** pour suivre les interventions de chaque limiteur. Les deux correctifs restent **HAUTEMENT EXPÉRIMENTAUX**.

Consultez les [notes de mise à jour](RELEASE_NOTES.md) avant de modifier une installation Soft-BSL ou un fichier BIN contenant des correctifs.

## Remerciements

Des idées partagées, des travaux techniques et des tests pratiques ont contribué à façonner BimmerStein ECU Tool. Remerciements spéciaux aux personnes qui ont apporté ces contributions :

| Contributeur | Contribution |
| --- | --- |
| [**NXT-Tronic**](https://github.com/NXT-Tronic) et [**grantUser**](https://github.com/grantUser) | Idées collaboratives et commentaires de développement |
| [**Diolum**](https://github.com/Diolum) | Idées partagées, MS41 de recherche et informations techniques |
| **Alpine** | Test bêta |
| **roimaomanik** | Test bêta |
| **Alphamk4** | MS41.0 test de correctifs |
| [**kimfreding**](https://github.com/kimfreding) et **jpiccari** | Travaux sur la somme de contrôle CRC-16 du MS41 à l’origine de [l’implémentation du calcul de la somme de contrôle](https://github.com/CAATZ/BimmerStein-ECU-Tool/blob/main/engines/bsl/ms41_checksum.py) |
| [**keyhana**](https://github.com/keyhana) | Support de C166 pour l'inspection de l'assemblage et du firmware |
| [**handmade0octopus**](https://github.com/handmade0octopus) | Références du protocole DS2 et l'idée de récupération du démarrage |

Les mentions de copyright et les licences des dépendances sont conservées avec le code correspondant et dans les [notifications de dépendances](THIRD_PARTY_NOTICES.md).

## Limites d'utilisation importantes

> [!IMPORTANT]
> **UNIQUEMENT POUR UTILISATION OFF-ROAD, EN COMPÉTITION, POUR LA RECHERCHE ET SUR BANCHE.** Vous êtes responsable du respect des lois applicables en matière d'émissions, de sécurité, d'immatriculation et autres.

> [!WARNING]
> **LE CODAGE EST TRÈS EXPÉRIMENTAL. SON UTILISATION EST DÉCONSEILLÉE CAR LES ESSAIS SONT ENCORE INCOMPLETS.** Cela vaut aussi pour la conversion guidée de la transmission. Si vous choisissez d’utiliser l’une de ces fonctions, conservez le codage d’origine et une sauvegarde complète. Prévoyez des modules de rechange ou un moyen de récupérer les modules que vous comptez coder.

> [!WARNING]
> **LA COUPE D'ALLUMAGE ET LE CONTRÔLE DE LANCEMENT SONT TRÈS EXPERIMENTAUX.** Ils n'ont pas fait l'objet d'une validation complète sur véhicule. Ne vous fiez pas à eux pour la protection du moteur. La coupe d'allumage peut envoyer du carburant non brûlé dans le pot d'échappement ; n'utilisez pas cette fonction avec des convertisseurs catalytiques installés. Les correctifs marqués **Non testé** n'ont pas encore été testés.

Utilisez une alimentation stable et régulée et conservez une sauvegarde originale vérifiée. Si une écriture échoue après le début de l'effacement, **maintenez le contact ON, laissez l'adaptateur connecté et gardez l'application ouverte**. Suivez les instructions de récupération affichées. Ne coupez pas l'alimentation tant qu'une session de récupération est disponible.

Après une écriture réussie, suivez les instructions de cycle d'allumage de l'application avant de vous reconnecter. L'installation ou la mise à jour de l'application Windows n'effectue pas d'écriture sur le calculateur.

## Flux de travail pris en charge

| Zone | Support |
| --- | --- |
| Familles d'ECU | MS41.0, MS41.1, MS41.2, MS41.3, MS42 et MS43 |
| Fichiers ROM complets | MS41: 256 KiB ; MS42/MS43: 512 KiB |
| Fichiers de calibration | MS41: 24 KiB ; MS42: 32 KiB ; MS43: 64 KiB |
| Diagnostic | Informations de l'ECU, mémoires de défaut prises en charge, valeurs en direct, tests des actionneurs et adaptations. |
| Modules du véhicule | Détection des défauts et codage avec profil précis pour les châssis et modules pris en charge |
| Stockage | MS41 Mémoire EEPROM de 512 octets ; MS42 Journal flash de 16 KiB ; MS43 Mémoire EEPROM de 2 KiB et banques flash brutes séparées de 16 KiB. |
| Travail hors ligne | Analyse d'image, sommes de contrôle, comparaisons, fichiers Bins, extraction de calibration et modifications de configuration prises en charge. |
| MS41 récupération | Soft-BSL et BSL matériel, y compris les dispositifs flash Intel et AMD/JEDEC pris en charge. |
| Récupération matérielle MS42/MS43 | BSL-Unbricker intégré via une entrée de démarrage manuelle ; candidat hors ligne en attente de qualification physique. |

Les fonctions disponibles dépendent du micrologiciel et du matériel détectés. Soft-BSL et le catalogue intégré de correctifs sont réservés au MS41. Pour MS42/MS43, importez votre propre liste XDF. La récupération matérielle MS42/MS43 utilise un mode distinct de BSL-Unbricker.

## Flashage et récupération

Le transfert automatique utilise le chemin rapide pris en charge et peut revenir au chemin standard DS2 lorsque le calculateur est confirmé prêt pour cela. MS41 et MS43 utilisent jusqu'à **187 500 baud** ; MS42 utilise jusqu'à **166 667 baud**. **Paramètres → Compatibilité — 125 000 bps** s'applique aux lectures et écritures haute vitesse prises en charge. Les diagnostics normaux utilisent 9 600 baud.

Les agents RAM MS42/MS43 sont temporaires : ils sont chargés en RAM pour l'opération et le calculateur est redémarré à la fin. Ils ne nécessitent pas l'installation d'un chargeur permanent. Les lectures effectuées via ce chemin nécessitent que le moteur soit arrêté.

La procédure de repli est limitée à un état récupérable avant l'effacement. Après le démarrage de la programmation, la récupération conserve la session active et l'image préparée. L’application ne rétablit pas la connexion et ne change pas de protocole de sa propre initiative.

Pendant une récupération MS41, **Flash → Terminer la récupération** libère l’adaptateur et supprime la possibilité de réessayer dans la session en cours. Les sauvegardes et journaux restent disponibles. La fin de la session ne confirme pas la réussite de l’écriture. Avant de redémarrer, suivez les consignes affichées pour le sélecteur de banque.

L’application respecte vos choix de sauvegarde et de vérification. Le calculateur doit finaliser l’écriture même si vous ne demandez pas de relecture. Pour remplacer le code de démarrage MS42/MS43, utilisez une lecture brute par agent RAM ou BSL matériel. Certains octets protégés peuvent rester illisibles via DS2. L’écriture du démarrage exige l’agent RAM et la confirmation **WRITE BOOT**. L’option de conservation de l’identité préserve le VIN, l’historique, les données d’appairage et les identifiants. La mémoire EEPROM distincte reste intacte.

### MS41 Soft-BSL

Soft-BSL installe un petit chargeur persistant dans la mémoire flash du calculateur via un flux de travail guidé. Le chargeur accepte ensuite l'agent Intel ou AMD/JEDEC correspondant via la connexion K-Line existante et l'exécute à partir de la RAM pour des lectures et des écritures rapides. Le fonctionnement normal Soft-BSL ne nécessite pas de connexion de banc séparée après l'installation.

L’assistant identifie le calculateur et la mémoire flash, prépare et vérifie le chargeur, puis contrôle la communication DS2 après la séquence de mise du contact. L’entrée temporaire est supprimée à la fin de l’installation. Sur les MS41.2 et MS41.3 compatibles, l’entrée permanente 0x2A (Door Magic V4) enregistre et vérifie les effacements en attente des défauts et des corrections de richesse avant un redémarrage normal par Soft-BSL. La mise à jour de l’application Windows laisse cette entrée intacte.

L’onglet Flash sélectionne automatiquement un chargeur compatible lorsqu’il le détecte. En cas d’interruption de l’écriture, gardez la session ouverte et suivez les consignes de récupération.

L'installation Soft-BSL modifie le micrologiciel du calculateur et est sensible à la récupération. Suivez chaque invite d'allumage et conservez une méthode de récupération appropriée à portée de main. Les workflows à double banque compatibles avec le 29F400BB peuvent gérer les deux moitiés ; les opérations de démarrage, de banque dorée et de banque croisée nécessitent la banque physique et le câblage corrects.

Ce chargeur MS41 persistant est distinct de la voie temporaire MS42/MS43 via un agent RAM, qui n'installe pas de chargeur dans la mémoire flash.

### MS41 récupération matérielle

Le flux de travail hardware-BSL peut restaurer un calculateur MS41 qui ne démarre pas via une connexion ASC0 directe et séparée. Il prend en charge les configurations Intel 28F200 et AMD/JEDEC 29F200/29F400 documentées. La programmation de la mémoire flash Intel nécessite une alimentation externe VPP/RP# correcte ; les périphériques AMD/JEDEC utilisent une méthode de programmation différente.

Consultez le [guide de récupération matérielle](https://github.com/CAATZ/MS41-BSL-Unbricker) pour le câblage et la configuration MS41. Ce guide couvre uniquement le MS41.

### Récupération matérielle MS42/MS43

Le **Récupération BSL** intégré peut charger un agent RAM via une entrée de démarrage matérielle manuelle C167, même lorsque le code de démarrage du calculateur installé est endommagé. Sélectionnez MS42 ou MS43 explicitement et utilisez les instructions de démarrage vérifiées pour ce calculateur. Chaque opération nécessite une nouvelle entrée de démarrage manuelle. Cette implémentation est un candidat hors ligne ; la récupération physique du calculateur et le timing de l'adaptateur ne sont pas encore qualifiés.

Lisez et enregistrez la mémoire flash brute de 512 KiB ou les données de calibrage de 32 KiB MS42 / 64 KiB MS43. La restauration complète conserve l'identité active et les données de la mémoire flash enregistrées par défaut ; **Restaurer la sauvegarde exacte** remplace les deux éléments à partir de l'image complète fiable sélectionnée. Elle ne restaure pas la mémoire EEPROM série distincte. Avant d'effacer, l'application enregistre la mémoire flash complète originale et la cible préparée, puis vérifie chaque secteur écrit et la lecture complète de la mémoire flash. Après un succès, suivez l'invite du cycle d'allumage manuel ; cette procédure ne réinitialise pas automatiquement le système à DS2.

Consultez les instructions [BSL-Unbricker](../../manual/fr-FR/USER_MANUAL.md) pour les détails sur la sauvegarde et la récupération des fichiers.

## Diagnostics, adaptations et codage

Le diagnostic indique l’identité du calculateur, les défauts et, si disponibles, les conditions de leur apparition. Il permet aussi de tester les actionneurs et de suivre les irrégularités de rotation par cylindre. La page **Adaptations** permet de lire les valeurs apprises et de réinitialiser les groupes pris en charge.

Sur MS41, la vue **Mémorisé** regroupe les défauts ayant atteint le seuil d’enregistrement. La vue **Secondaire** comprend aussi les défauts non confirmés. Un code peut figurer dans les deux vues. L’effacement des défauts moteur vide les deux mémoires puis lance leur relecture. Après un effacement ou une réinitialisation, coupez le contact et attendez l’arrêt complet du calculateur. Remettez le contact et répétez la lecture avant de démarrer ou de programmer.

Le balayage du véhicule étend les diagnostics aux modules de transmission, ABS et autres pris en charge. Le codage et la conversion guidée des transmissions manuelles/automatiques utilisent des profils de véhicule et de module précis, avec historique, sauvegarde et vérification. Un module non pris en charge ou une combinaison de modules donneur n'est pas considéré comme interchangeable. **Le codage et la conversion de transmission restent TRÈS EXPÉRIMENTAUX et ne sont pas recommandés avant des tests supplémentaires.**

## Données et identité de l'ECU

Sur MS42/MS43, **Lire l’identité / l’historique** consulte les identifiants et les enregistrements de programmation. Pour sauvegarder le contenu, sélectionnez le journal flash, la mémoire EEPROM ou les banques flash selon le calculateur. L’application distingue la mémoire sélectionnée de la sauvegarde ouverte.

L'éditeur de stockage affiche les unités et les champs nommés, le cas échéant. Les valeurs inconnues restent brutes ou en lecture seule. L'application d'une modification met à jour la sauvegarde chargée ; la restauration vers le calculateur est une action distincte et confirmée. Les champs dépendants de la calibration nécessitent la calibration correspondante.

La modification du VIN et la remise facultative à l’état vierge sont indépendantes de la programmation habituelle. La remise à l’état vierge efface les données d’appairage prises en charge et, si l’option est sélectionnée, le VIN et l’historique de programmation. Elle ne synchronise pas automatiquement le calculateur avec l’EWS. Consultez le [guide MS42/MS43](MS42_MS43.md) et le [guide EEPROM du MS41](MS41_EEPROM.md).

MS41 L'éditeur EEPROM comprend des champs décodés, une inspection brute, des tableaux de correction d'avance à l'allumage, annuler/refaire et des comparaisons nommées pour les configurations connues. La réparation de la vérification des données est une action explicite ; la réparation d'une vérification ne prouve pas que les valeurs stockées sont correctes. La restauration de l'EEPROM est distincte de la programmation ROM classique.

## Données en direct et enregistrement

Les données en direct couvrent les valeurs du moteur, telles que le régime moteur, les températures, la position du papillon, le débit d'air, l'allumage, les corrections de carburant, les valeurs des capteurs d'oxygène et les tensions d'alimentation. La disponibilité des canaux et l'échelle sont conformes au profil du calculateur détecté. Les valeurs sans mappage vérifié restent indisponibles plutôt que d'utiliser une adresse supposée.

**Valeurs**, **Graphiques** et **Instruments** partagent vos canaux sélectionnés. Visualisez les données en direct ou ouvrez un fichier CSV enregistré, ajustez les séparateurs du panneau et enregistrez vos instruments préférés. L'enregistrement CSV conserve la session complète ; le visualiseur en direct conserve un historique récent limité. Arrêtez l'acquisition de données avant de modifier les paramètres de l'enregistreur.

Les modes et les fréquences d'interrogation dépendent de l'enregistreur sélectionné. MS41 prend en charge les lectures groupées DS2 et l'interrogation Telegram, avec des définitions d'enregistreur compatibles disponibles avec les profils inclus. L'interrogation des données en direct n'écrit pas la mémoire flash du calculateur.

## Analyse de la ROM et des fichiers binaires

L'analyseur ROM examine le firmware enregistré sans connexion au calculateur. Importez les définitions de calibration correspondantes pour identifier les paramètres et les tables pris en charge ; la vue des paramètres peut être détachée pour plus d'espace de travail. Vérifiez que les définitions correspondent à l'image avant d'interpréter les adresses ou les valeurs.

**Fichiers BIN** organise les lectures, les importations et les fichiers préparés avec des notes, des sommes de contrôle et des comparaisons. Les dossiers correspondent aux répertoires réels du dossier **backups/** ; le déplacement ou le renommage des fichiers conserve leurs métadonnées enregistrées lorsque la correspondance est claire. Les fichiers pris en charge s'ouvrent dans les vues d'analyse, de configuration ou de correctif de l'application.

Sélectionnez deux entrées pour comparer leurs hachages, les logiciels identifiés, les sommes de contrôle, les correctifs et les plages d'octets modifiés. Les filtres de dossier et de recherche aident à gérer une bibliothèque plus importante ; les images importées et préparées conservent leurs propres entrées et métadonnées. Les répertoires de stockage de récupération sont exclus de la recherche normale de la bibliothèque.

Les menus **Ouvrir dans**, **Organiser** et **Parcourir** regroupent les outils d’analyse, la gestion des fichiers et l’accès aux journaux et aux fichiers de récupération. Une version compatible de [BimmerStein Tuning Suite](https://github.com/CAATZ/bimmerstein-tuning-suite) peut recevoir une copie modifiable du BIN. Vous pouvez ensuite réimporter le résultat enregistré dans **Fichiers BIN**.

## Correctifs MS41

L’onglet **Correctifs** identifie les versions installées et obsolètes, vérifie les dépendances et les chevauchements, applique les réglages et corrige les sommes de contrôle. Après vérification, vous pouvez enregistrer un BIN sous le nom choisi, exporter une copie ou programmer le calculateur avec une image temporaire. Les options dépendent de la variante et du micrologiciel. Le MS41 utilise le catalogue intégré. Pour MS42/MS43, consultez [l’importation d’une liste XDF et l’annulation des modifications](MS42_MS43.md#community-patch-lists).

Chaque version conserve son propre statut de test. Les correctifs **Non testé** restent non testés ; **la coupure d'allumage et le contrôle de lancement sont TRÈS EXPÉRIMENTAUX** et n'ont pas terminé la validation du véhicule. N'utilisez pas ces fonctions pour la protection du moteur, et n'utilisez pas la coupure d'allumage avec des convertisseurs catalytiques installés.

Chaque package Windows inclut `BimmerStein MS41 Patch Definitions.xml` à côté de l'exécutable. Il expose les éléments de calibration introduits par les correctifs pris en charge à un éditeur de calibration compatible. Installez le correctif correspondant avant de modifier ses tables, et assurez-vous que la variante du calculateur, la calibration et la version du correctif correspondent. Une définition incorrecte peut pointer vers les mauvaises adresses.

## Installation et mises à jour

1. Choisissez x64 pour Windows 64 bits ou x86 pour Windows 32 bits. Utilisez le package **"Windows 7"** distinctement étiqueté sur Windows 7 SP1.
2. Exécutez le programme d'installation, ou extrayez l'intégralité de l'archive ZIP portable dans un dossier accessible en écriture.
3. Installez le pilote pour votre adaptateur FTDI, puis démarrez **BimmerStein ECU Tool**.

Depuis la bêta 22, ouvrez **Paramètres → Mises à jour du logiciel** pour consulter la liste signée des mises à jour. Pour la version portable, extrayez le ZIP complet dans un nouveau dossier dont le chemin est court. Sauvegardez vos fichiers avant la mise à jour.

Conservez le dossier complet de l'application ensemble. Les environnements d'exécution requis, les ressources, le manuel et les avis de licence sont inclus. Les installateurs utilisent un emplacement par utilisateur ; les mises à jour conservent un emplacement d'installation existant. Comparez les téléchargements avec les sommes de contrôle SHA-256 des versions. Les paquets peuvent ne pas être signés.

D2XX est préféré pour les transferts FTDI rapides pris en charge. Les chemins normaux DS2 et les modes BSL matériels compatibles peuvent utiliser la liaison série standard lorsque D2XX n'est pas disponible.

L'application stocke les fichiers de lecture et de récupération dans **backups/** et les journaux de session dans **logs/**, à côté de l'exécutable. Ces fichiers peuvent contenir des informations d'identification du VIN et du calculateur ; conservez-les confidentiels et effectuez une sauvegarde avant de remplacer un dossier portable.

## Documentation et support

- [Manuel d'utilisation](../../manual/fr-FR/USER_MANUAL.md) et [PDF illustré](../../output/pdf/BimmerStein-ECU-Tool-User-Manual-fr-FR.pdf)
- [MS42/MS43 support](MS42_MS43.md) et [MS41 EEPROM](MS41_EEPROM.md)
- [Notes de version](RELEASE_NOTES.md)
- [Outil de récupération Hardware-BSL](https://github.com/CAATZ/MS41-BSL-Unbricker)
- [BimmerStein Tuning Suite](https://github.com/CAATZ/bimmerstein-tuning-suite)
- [Signaler un problème](https://github.com/CAATZ/BimmerStein-ECU-Tool/issues)

L'étiquette de build ouvre **À propos**, y compris l'exportation du package de support. Les rapports doivent inclure le logiciel du calculateur, la version de Windows, l'adaptateur, l'opération, le message exact et la dernière étape effectuée. Supprimez les informations personnelles avant de partager les journaux ou les captures d'écran. Les ROM brutes ne sont pas inclus dans les packages de support.

## Licence et avertissement

Copyright (C) 2026 CAATZ. Distribué sous [GNU GPL version 3](../../LICENSE) (GPL-3.0-only). Les [avis relatifs aux dépendances](THIRD_PARTY_NOTICES.md) et les [textes des licences](../../THIRD_PARTY_LICENSES/) sont inclus.

Le logiciel est fourni "tel quel", sans garantie. La programmation, le codage, les correctifs et la récupération du calculateur peuvent entraîner une perte de données, un calculateur qui ne démarre pas, des dommages au moteur ou au véhicule, ou un comportement dangereux. Vous assumez les risques liés à son utilisation et vous êtes responsable des sauvegardes, d'une alimentation stable et de la récupération. La vérification hors ligne ne garantit pas un comportement physique sur chaque calculateur ou véhicule.

BimmerStein ECU Tool est un logiciel indépendant et n'est affilié ni approuvé par BMW AG ou les fabricants d'interfaces. Rien dans ce document ne limite les droits accordés en vertu de la GNU GPL version 3.
