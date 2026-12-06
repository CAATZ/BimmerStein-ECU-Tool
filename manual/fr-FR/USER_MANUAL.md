# Manuel d’utilisation de BimmerStein ECU Tool

**Programmation et diagnostic BMW MS41, MS42 et MS43**

Version 0.1.0b22 - Windows x64/x86 et Windows 7 x64/x86

Documentation mise à jour le 5 décembre 2026.

BimmerStein ECU Tool réunit dans une application de bureau la programmation de la mémoire flash, le diagnostic, les données en temps réel, la configuration du calculateur et le travail hors ligne sur les fichiers. Sur MS42 et MS43, les lectures et écritures rapides prises en charge utilisent des agents temporaires en RAM. Sur MS41, l’application propose également un Soft-BSL persistant, une récupération par amorçage matériel et un catalogue de correctifs du micrologiciel.

<!-- pagebreak -->

## Consignes de sécurité

Lisez cette section avant de connecter un calculateur ou de lancer une procédure d’écriture.

> [!IMPORTANT]
> **UNIQUEMENT POUR UTILISATION OFF-ROAD, EN COMPÉTITION, POUR LA RECHERCHE ET SUR BANCHE.** N'utilisez pas ce logiciel pour modifier un véhicule utilisé sur des voies publiques. L'utilisateur est responsable du respect des lois applicables en matière d'émissions, de sécurité, d'immatriculation et autres.

- Utilisez une alimentation régulée et stable sur le véhicule comme au banc.
- Confirmez le port COM sélectionné, le mode de câblage, la variante du calculateur, la famille de puces flash et la taille du fichier.
- Laissez le contact mis et maintenez l’alimentation pendant toute l’écriture.
- Ne débranchez pas l’adaptateur FTDI pendant la programmation.
- Une sauvegarde est recommandée, mais l'onglet Flash respecte le choix de sauvegarde de l'opérateur.
- Activez la vérification de lecture en retour lorsque une comparaison de bytes indépendante est requise.
- Conservez une méthode de récupération matérielle appropriée pour les travaux sur la région de démarrage ou le firmware expérimental.

> [!WARNING]
> **LE CODAGE ET LA CONVERSION DE TRANSMISSION SONT HAUTEMENT EXPÉRIMENTAUX. LEUR UTILISATION EST DÉCONSEILLÉE EN ATTENDANT D’ESSAIS COMPLÉMENTAIRES.** La coupure d’allumage et la gestion du départ arrêté sont également **HAUTEMENT EXPÉRIMENTAL** et leur validation sur véhicule n’est pas terminée. Les correctifs portant la mention **Non testé** n’ont pas encore été testés.

> [!DANGER]
> Si l’écriture échoue après le début de l’effacement, laissez le contact mis et l’adaptateur branché. Gardez l’application ouverte et choisissez **Réessayer la récupération de la mémoire flash** tant que cette option est disponible. Attendez que l’application autorise explicitement le cycle de contact, suivez les instructions affichées, puis choisissez **Confirmer le cycle de contact** pour libérer la session et vous reconnecter.

> [!WARNING]
> Les écritures dans la zone de démarrage peuvent remplacer le code requis pour le démarrage normal du calculateur. Une écriture de démarrage interrompue peut rendre le calculateur impossible à démarrer et nécessiter une récupération matérielle. L'inclusion du code de démarrage nécessite une confirmation **WRITE BOOT** explicite.

### Après une programmation réussie

Chaque écriture réussie dans l'onglet Flash se termine par la même instruction :

1. Coupez le contact.
2. Attendez au moins 10 secondes.
3. Remettez le contact.

La finalisation de la mémoire Flash et toute vérification de lecture sélectionnée se terminent avant cette étape. Après une écriture complète de la ROM, reconnectez-vous afin que l'application détecte le nouveau programme et ses chemins de transfert disponibles.

Après avoir programmé un MS42 ou un MS43 avec succès, vous pouvez vous déconnecter, puis vous reconnecter au même calculateur ou à un autre. L’application identifie le calculateur connecté et affiche les opérations disponibles.

Si une écriture a été interrompue et que l'application propose une nouvelle tentative, maintenez le contact sur ON et laissez l'adaptateur connecté. Terminez l'écriture conservée avant de suivre les instructions de flash réussi.

<!-- pagebreak -->

## Fonctions prises en charge

| Zone | Fonctions prises en charge | Limite importante |
| --- | --- | --- |
| Familles d'ECU | MS41.0/.1/.2/.3, MS42 et MS43 | Les fonctionnalités suivent les logiciels et matériels détectés. |
| Communication normale | DS2 via K-Line à 9 600 bauds | Un transfert plus rapide ne modifie pas la vitesse de diagnostic normale. |
| Transferts rapides | MS41/MS43 jusqu'à 187 500 baud ; MS42 jusqu'à 166 667 baud | Les paramètres offrent un choix de compatibilité enregistré en 125 000-baud. |
| MS42/MS43 agent RAM | Lectures et écritures temporaires à haute vitesse | Nécessite un code de démarrage/service correspondant ; moteur arrêté. |
| MS41 Soft-BSL | Chargeur persistant plus agents RAM | L'installation guidée modifie le micrologiciel du calculateur. |
| MS41 Matériel BSL | Intel 28F200 et AMD/JEDEC 29F200/29F400 | Câblage direct ASC0, et non K-Line standard. |
| Matériel BSL MS42/MS43 | Récupération intégrée avec une entrée de démarrage manuelle C167 | Candidat hors ligne ; la récupération physique et le timing de l'adaptateur ne sont pas encore qualifiés. |
| Fichiers complets | MS41: 256 KiB ; MS42/MS43: 512 KiB | Associez la famille et l'opération prévue. |
| Fichiers de réglage | MS41: 24 KiB ; MS42: 32 KiB ; MS43: 64 KiB | Associez le calibrage à son programme. |
| Paquets Windows | x64/x86 et paquets Windows 7 x64/x86 séparés | Choisissez le système d'exploitation et l'architecture corrects. |

MS42 Révisions de l'application : **0110C6, 0110C7 et 0110CA**. MS43: **430037, 430055, 430064, 430065, 430066, 430069 et 43X001**. Le transfert de la RAM vérifie également le code de démarrage/de service. Les variantes de démarrage reconnues sont basées sur MS42 0110C6 et MS43 430055/430069 ; les démarrages inconnus utilisent le firmware standard DS2, le cas échéant. La prise en charge des révisions ne garantit pas les tests physiques de chaque calculateur.

### MS41 Familles de puces flash

- **Intel 28F200** utilise l'ensemble de commandes Intel. Les opérations d'effacement/de programmation Hardware-BSL nécessitent l'alimentation externe correcte de 12 V VPP/RP#.
- **AMD/JEDEC 29F200 et 29F400** utilisent l'ensemble de commandes AMD et sont des dispositifs à alimentation unique. N'appliquez pas les exigences Intel VPP à ces dispositifs.
- Une opération sur un composant 29F400 doit également sélectionner la moitié supérieure ou inférieure visible appropriée.

<!-- pagebreak -->

## Installation et premier démarrage

Dans Paramètres, ouvrez Langue et choisissez « English », « Spanish » ou « French ». Si une opération ou une session de récupération est en cours, le changement prend effet à sa fin.

### Programme d'installation Windows

1. Téléchargez la version x64 pour Windows 64 bits ou la version x86 pour Windows 32 bits. Sur Windows 7 SP1, choisissez le package Windows 7, qui est étiqueté séparément.
2. Exécutez-le pour une installation par utilisateur sans nécessiter de droits d'administrateur.
3. Installez le pilote pour l'adaptateur FTDI prévu, puis lancez **BimmerStein ECU Tool**.

Le dossier de l'application et les raccourcis sont nommés **BimmerStein ECU Tool**. Une mise à jour conserve l'emplacement d'installation existant.

### Package Windows portable

1. Vérifiez la somme de contrôle ZIP de la version par rapport au fichier correspondant `.zip.sha256` lorsqu'il est fourni.
2. Extrayez complètement le fichier ZIP dans un dossier accessible en écriture.
3. Exécutez `BimmerStein ECU Tool.exe` depuis le dossier d'application extrait.

Conservez le dossier extrait complet ensemble. Les environnements d'exécution de l'application, les ressources du protocole, les descripteurs de correctifs et les charges utiles de l'agent RAM sont requis en plus de l'exécutable.

L'exécutable peut ne pas être signé avec un certificat de code. Windows peut afficher un avertissement indiquant un éditeur inconnu. Vérifiez l'exactitude du programme d'installation ou du fichier ZIP téléchargé par rapport à son fichier `.exe.sha256` ou `.zip.sha256` correspondant, ou à son entrée dans `SHA256SUMS.txt`, avant de continuer.

### Mises à jour Windows

Installez la bêta 22 manuellement. Pour les prochaines versions, ouvrez **Paramètres → Mises à jour du logiciel**. La recherche quotidienne et le téléchargement automatique sont facultatifs. L’application vérifie la signature de la liste des mises à jour et contrôle le téléchargement. Vous choisissez quand lancer l’installation. Pour la version portable, extrayez le ZIP dans un nouveau dossier.

Terminez les opérations sur le calculateur, enregistrez vos modifications et fermez les autres instances avant l’installation. Conservez le dossier portable d’origine et ses données jusqu’à la vérification de la nouvelle copie. Si la recherche en ligne est indisponible, utilisez la page des versions et vérifiez la somme de contrôle manuellement. La compatibilité avec Windows 7 SP1 reste à tester sur ce système.

### Pilote de l'interface

Installez le pilote pour l'adaptateur FTDI sélectionné. D2XX est préféré pour le mode natif-rapide standard DS2, Soft-BSL et pour le BSL matériel. Lorsque D2XX n'est pas disponible, les chemins normaux DS2 et les BSL matériels pris en charge peuvent utiliser le fallback série standard à leurs débits compatibles.

### Dossiers de données

L'application portable crée des données modifiables à côté de l'exécutable :

- `backups/` pour les lectures enregistrées, les images générées et les éléments de récupération.
- `logs/` pour les journaux de session et les détails de diagnostic.

Chaque package inclut `BimmerStein MS41 Patch Definitions.xml` à côté de l'exécutable pour une utilisation avec un éditeur de calibration compatible. L'analyseur de ROM stocke les définitions importées par l'utilisateur dans `%LOCALAPPDATA%\BimmerStein ECU Tool\definitions\`. Cela conserve la définition sélectionnée lorsque le dossier de l'application portable est remplacé lors d'une mise à jour.

Traitez les ROM complètes et les journaux comme des informations confidentielles. Ils peuvent contenir un numéro de châssis (VIN), une identité de calibration, une identité de calculateur et un historique des opérations.

<!-- pagebreak -->

## Fenêtre principale

![Espace de travail de la mémoire flash principale](images/application-overview.png)

La barre de connexion reste visible au-dessus de tous les onglets. Elle contient la sélection DS2 COM normale, le bouton Connecter, le choix de connexion directe, l'état de la connexion, la variante du calculateur et les informations sur le mode de transfert. Les contrôles de journalisation et de progression partagés restent visibles en dessous.

La connexion **Connecter** a une limite de 30 seconde et offre le bouton **Annuler** pendant l'identification. L'annulation ou le dépassement du délai de connexion restaurent les contrôles hors ligne, et la fenêtre peut se fermer même si le pilote série reste bloqué. L'adaptateur reste réservé jusqu'à ce que l'appel en attente et le nettoyage soient terminés ; reconnectez-vous uniquement lorsque le contrôle de connexion devient à nouveau disponible. Cela s'applique à l'identification normale ; les écritures actives et la récupération conservée conservent leurs protections existantes.

### Connexion par ligne K et connexion directe

- Laissez l'option **Connexion directe** désactivée pour une ligne K simple ou un adaptateur OBD-II.
- Sélectionnez cette option uniquement pour une connexion ASC0 en duplex intégral qui n'écho les octets transmis.
- Choisissez le mode de câblage avant de connecter. Il est verrouillé tant qu'une session utilise le port.
- Le BSL matériel dispose de son propre sélecteur COM car il utilise généralement un adaptateur et un câblage distincts.

<!-- pagebreak -->

### Ordre des onglets

| Onglet | Objectif principal |
| --- | --- |
| Programmation | Lectures/écritures complètes via le chemin de transfert sélectionné automatiquement. |
| Informations calculateur | Affichez les informations d'identification, de firmware, de calibration, de VIN, de puce et de chargeur. |
| Diagnostic | Analysez les modules du véhicule, gérez les mémoires de défaut prises en charge et effectuez des tests contrôlés des actionneurs du moteur. |
| Codage | Lisez et modifiez les paramètres du module reconnus, ou effectuez la conversion de transmission guidée. |
| Données en temps réel | Interrogez les canaux pris en charge pour le calculateur connecté et enregistrez les données au format CSV. |
| Adaptations | Lisez les adaptations du débit de carburant, de l'accélérateur et du cliquetis, ou réinitialisez les valeurs apprises sélectionnées. |
| Mémoire EEPROM / Données ECU | MS41 Outils de la mémoire EEPROM, ou MS42/MS43 sauvegarde/édition des informations d'identification/historique et de stockage. |
| Partielle / Complète | Extrayez ou combinez les fichiers de calibration à l'aide de l'image complète correspondante. |
| Fichiers BIN | Catalogue, lectures, sauvegardes, images générées et notes. |
| Correctifs | Composez, détectez, migrez ou supprimez les correctifs de firmware MS41 pris en charge. |
| Configuration du calculateur | Inspectez et modifiez les commutateurs de configuration de calibration pris en charge. |
| VIN / EWS | Modification du numéro de châssis (VIN) et alignement ou synchronisation spécifiques au modèle pour le système EWS. |
| Analyseur de ROM | Inspectez un fichier BIN hors ligne, sans vous connecter à une ECU. |
| Soft-BSL | Installez et utilisez le chargeur MS41 Soft-BSL persistant. |
| Récupération BSL | MS41 récupération matérielle et une voie de récupération manuelle distincte, via MS42/MS43. |

<!-- pagebreak -->

## Onglet de programmation

![Contrôles et état de transfert de l'onglet Mémoire Flash](images/flash-workflow.png)

L'onglet Flash est le point de départ habituel pour la lecture et l'écriture du calculateur.

### Choisissez l'opération

- **Lire complètement** enregistre 256 KiB pour MS41 ou 512 KiB pour MS42/MS43..
- **Lire la calibration** enregistre 24 KiB pour MS41, 32 KiB pour MS42 ou 64 KiB pour MS43..
- **Écrire l'image complète** programme les régions d'image complètes prises en charge, tout en respectant les contrôles d'écriture du secteur de démarrage.
- **Écrire la calibration** accepte une correction ou une image ROM complète correspondante. L’application programme uniquement la région de calibration.

**Lire la calibration** enregistre les octets de la calibration exactement tels qu'ils ont été lus. MS41 et MS42 peuvent vérifier et corriger leurs sommes de contrôle de calibration à partir de la calibration seule. Sur MS43, la calibration de 64 KiB contient tout ce qui est nécessaire pour vérifier sa CRC16. La somme de contrôle du moniteur séparée utilise une référence de 40 octets provenant du programme correspondant. L’application tente d’enregistrer cette référence pour les modifications hors ligne ultérieures. Un fichier BIN exporté contient uniquement les octets de calibration originaux. Si le calculateur ne peut pas fournir la référence, la lecture réussit toujours et le résultat affiche le verdict CRC16 et une somme de contrôle du moniteur non vérifiée. Une opération **Lire complètement** MS43 utilise la référence déjà présente dans l'image capturée.

L'outil de fusion de réglages hors ligne a son propre interrupteur **Corriger les sommes de contrôle lors de la fusion**. Par défaut, il est activé pour MS41, MS42 et MS43.. Le désactiver conserve les champs de somme de contrôle fournis dans l'image fusionnée. Le paramètre de correction de l'onglet Flash s'applique aux écritures du calculateur.

Sur MS42/MS43, une lecture complète DS2 de la version d'origine est une image de diagnostic : les zones protégées ou réservées peuvent contenir des octets FF au lieu du contenu réel de la mémoire flash. Sa taille de fichier de 512 KiB ne la rend pas une sauvegarde complète du démarrage/de l'identité. Utilisez l'agent RAM pour une capture complète de la mémoire flash lorsque cela est possible, et vérifiez la source de lecture enregistrée avec l'image sauvegardée dans les dossiers Bins. Les lectures complètes MS41 indiquent également si les octets proviennent de la Soft-BSL RAM ou de la version DS2. d'origine. Une mémoire EEPROM séparée nécessite sa propre opération de sauvegarde.

### Sélection du transfert automatique

Sur MS42/MS43, le mode automatique sélectionne l'agent RAM temporaire lorsqu'il est compatible. Cette opération ne nécessite pas de lecture séparée en mode démarrage de chaque calculateur. L'agent suspend le fonctionnement normal du calculateur et le redémarre une fois l'opération terminée, donc maintenez le moteur arrêté. L’application demande une confirmation avant de lancer une lecture normale qui pourrait activer l'agent RAM. Le même message s'affiche lors du démarrage d'une nouvelle lecture MS41 Soft-BSL. Une lecture via une session de récupération MS41 déjà enregistrée continue d'utiliser cette session. Si l'opération échoue, la restauration vers la version DS2 d'origine est possible uniquement après confirmation d'un état de diagnostic sûr. La fonction "Force DS2" sélectionne le chemin de la version d'origine.

Sur MS41, l'application sélectionne l'une de ces routes :

1. **Soft-BSL** lorsque le chargeur persistant est détecté. Il démarre au niveau le plus élevé pris en charge et tente les niveaux inférieurs Soft-BSL uniquement avant l'effacement.
2. **Native-fast DS2** sur un calculateur d'origine compatible via D2XX.. Un échec de la vérification haute vitesse de pré-effacement peut redémarrer l'opération complète, mais seulement après confirmation de l'état normal du calculateur DS2.
3. **Normal DS2 à 9600** lorsque l'itinéraire accéléré n'est pas disponible.

Le retour arrière est autorisé uniquement avant l'effacement. Une fois que l'effacement a peut-être commencé, l'application conserve la session active pour la récupération au lieu de modifier les interfaces de communication.

### Options d'écriture

Ces contrôles s'appliquent à la famille de calculateurs sélectionnée. Les écritures complètes MS42/MS43 préservent généralement le code de démarrage et l'identité protégée. **Inclure le code de démarrage** nécessite l'agent RAM et une confirmation typée **WRITE BOOT** ; la version standard DS2 n'offre pas d'écriture du code de démarrage. **Préserver l'identité du calculateur pendant les écritures du code de démarrage** copie le VIN/AIF actuel, l'ISN/l'appairage et les identifiants du calculateur dans l'image préparée. Les mémoires EEPROM et flash persistantes sont préservées. Les secteurs de démarrage sont soumis à une lecture en retour obligatoire.

Sur MS42/MS43, **Sauvegarder avant écriture** enregistre un fichier complet de 512 KiB avant une écriture de calibration, une écriture complète ou une écriture complète avec le secteur de démarrage inclus. L'agent RAM lit les octets flash bruts. Si vous forcez DS2 ou si l'opération revient en toute sécurité à DS2, la sauvegarde est une image de diagnostic complète. Elle peut contenir `FF` là où le calculateur n'a pas fourni d'octets. Les deux fichiers ont la même taille. Les écritures du secteur de démarrage nécessitent l'agent RAM. Lorsque **Corriger les sommes de contrôle** est désactivé, la revue de l'écriture de calibration vous avertit et conserve les octets de somme de contrôle de votre fichier sélectionné. Pour une écriture complète avec la correction désactivée, la revue identifie les incompatibilités de sommes de contrôle ou les régions non vérifiées et vous permet d'annuler ou de continuer. Un remplacement explicite du secteur de démarrage doit toujours réussir les vérifications de l'image du secteur de démarrage. La vérification de la relecture a son propre interrupteur.

Les options de banque HAUT/BAS ci-dessous s'appliquent uniquement à la MS41..

- **Correction des sommes de contrôle** est activée par défaut et corrige l'image finale préparée, y compris ses champs de somme de contrôle de démarrage, de programme et de calibration.
- **Sauvegarde avant écriture** enregistre l'image complète de MS41 de 256 KiB dans le dossier Bins avant une modification ou une écriture complète. La désactivation de cette option permet de sauter cette lecture facultative. Pour une modification de la configuration complète de la mémoire vive, le logiciel utilise la source non modifiée déjà enregistrée dans le dossier Bins.
- **Vérifier après l'écriture** effectue une vérification de lecture octet par octet côté hôte, avec un indicateur de progression cumulatif pour les régions sélectionnées.
- La finalisation de la mise à jour flash côté ECU est indépendante de la case à cocher facultative "Vérification de la relecture par l'hôte".
- Pour une écriture complète, **Write boot** désactivé conserve la zone de démarrage de 8 KiB, y compris son identité. **Graft identity** est inactif car ces octets sont déjà conservés.
- **Écrire le secteur de démarrage** utilise le secteur de démarrage d'un fichier marqué "TOP". **Copier l'identité** copie les octets de production/AIF actifs **670** dans celui-ci ; désactivé conserve l'identité du fichier.
- Soft-BSL lit uniquement les octets de préservation requis, une seule fois lors de la connexion à l'agent RAM, avant l'effacement. Il écrit ensuite l'image TOP complète, y compris le secteur grossier qui contient la zone de démarrage. La tentative de réexécution utilise la même image préparée.
- Les écritures de paramètres/démarrage en bas de la mémoire conservent leur comportement d'activation existant.

<!-- pagebreak -->

## Échec et récupération de la session

### Échec avant effacement

Avant l’effacement, les modes de transfert rapide compatibles peuvent réessayer à un débit inférieur ou revenir au protocole DS2 d’origine, à condition d’avoir confirmé que le calculateur est dans l’état requis. Une écriture de la zone d’amorçage des MS42/MS43 ne peut pas se poursuivre via le protocole DS2 d’origine, car celui-ci ne permet pas d’écrire le code d’amorçage.

### Échec après effacement

Une fois l'effacement commencé, le changement du débit en bauds, la réouverture du port ou le cycle d'allumage peuvent supprimer le seul chemin de récupération en direct. L'application conserve donc :

- La session actuelle de l'adaptateur présente une erreur d'écriture DS2, qu'elle soit normale ou rapide.
- L'agent RAM chargé et la propriété du port en cas d'échec d'écriture Soft-BSL ou MS42/MS43 de l'agent RAM.
- Les octets cibles exacts préparés sont nécessaires pour une nouvelle tentative dans la même session.

MS42/MS43 conserve sa cible préparée et sa session RAM active pour la lecture et la récupération de secteurs. Utilisez le bouton "Réessayer" proposé pour cette opération ; ne modifiez pas le fichier, le taux ou les options de démarrage pendant la récupération.

MS41 Tente d'abord la récupération prise en charge par le protocole actif :

- **DS2:** une réponse de programme incertaine déclenche une lecture de ce paquet. Les octets correspondants permettent de continuer l'écriture. Les octets vides peuvent être renvoyés, avec un total de trois tentatives de paquet. La calibration rapide native peut également continuer au premier octet non correspondant lorsque le reste de ce paquet est prouvé effacé. Il ne renvoie jamais le préfixe déjà enregistré.
- **Écriture complète normale DS2 et native-fast :** Un paquet partiel confirmé peut déclencher une relecture automatique de la phase d'effacement/d'écriture échouée. Si la calibration échoue après la phase de programmation, seule la calibration est effacée et réécrite. DS2 efface les régions définies par le firmware, et non les paquets individuels. Une relecture supplémentaire, demandée par l'opérateur, est disponible lorsque la session conservée le permet.
- **Calibration native-fast :** Un autre effacement pendant la session haute vitesse interrompue n'est pas pris en charge. L'application conserve la connexion, mais n'offre pas de ré-effacement qui serait rejeté par le calculateur.
- **Soft-BSL :** jusqu'à neuf transmissions de paquets identiques gèrent les erreurs pouvant être corrigées. Un trame interrompu est vidé avant qu'une lecture protégée par CRC ne confirme la communication. Une discordance confirmée qui nécessite un effacement peut rejouer un secteur physique sélectionné une seule fois, en utilisant l'image préparée. Une relecture conservée à la demande par l'opérateur est disponible si la reprise automatique ne peut pas se terminer.

Ces vérifications s'effectuent après les erreurs ; elles n'ajoutent pas de lecture en retour aux écritures réussies. La finalisation obligatoire de DS2 et la vérification optionnelle sélectionnée s'exécutent toujours après la reprise.

Suivez exactement le message de récupération en rouge. Maintenez le contact du véhicule en position ON pendant que la session est active. Sélectionnez **Réessayer la récupération de la mémoire flash** uniquement lorsque cela est proposé ; ne modifiez pas indépendamment le débit en bauds ni ne vous reconnectez. Utilisez les instructions contrôlées de cycle d'allumage de l'application lorsqu'elle indique qu'un cycle est nécessaire.

### Quand le BSL matériel est requis

Utilisez le flux de travail BSL-Unbricker lorsque la procédure DS2 normale ne démarre plus et qu'aucune session de récupération ne peut restaurer le calculateur. Sélectionnez la famille correcte : MS41 utilise sa connexion ASC0 directe documentée ; MS42/MS43 utilise un démarrage matériel manuel via la ligne K. La voie MS42/MS43 reste une option hors ligne en attente de qualification physique.

> [!DANGER]
> N'expérimentez pas avec les lignes de réinitialisation, les cycles d'allumage, la tension VPP ou les sélections de famille de puces pendant une session de récupération conservée. Enregistrez la session au préalable. Utilisez uniquement le BSL matériel lorsque le chemin de récupération conservée n'est plus disponible ou ne peut pas récupérer le calculateur cible, en suivant les instructions de connexion et de saisie manuelle spécifiques à la famille sélectionnée.

<!-- pagebreak -->

## Informations calculateur, diagnostic et données en temps réel

![Espace de travail d'informations du calculateur](images/diagnostics.png)

### Informations calculateur

Utilisez le bouton "Lire les informations du calculateur" après la connexion. L'onglet peut afficher la variante de calculateur détectée, l'ID du firmware/calculateur, l'ID de calibration, le VIN, les chaînes d'identification, la signature du pilote flash, la famille de la puce flash et le marqueur Soft-BSL, le cas échéant.

Si l'identification MS41.2 et MS41.3 est ambiguë, utilisez une image complète ou les marqueurs de programme et de calibration plus robustes plutôt que de vous fier uniquement à l'ID du calculateur partagé.

MS42/MS43 affiche également le numéro du calculateur, le code ISN et l'historique de programmation, le cas échéant. Si l'historique de programmation n'est pas disponible, la connexion normale et la lecture des défauts peuvent continuer à partir du matériel et du logiciel identifiés. Les opérations qui dépendent des enregistrements d'identité en temps réel nécessitent toujours ces enregistrements. La tension d'alimentation après le relais et la tension d'alimentation de l'allumage (KL15) sont des mesures distinctes. Le câblage sur banc ne peut pas alimenter les deux chemins ; comparez le circuit approprié avec votre tension d'alimentation mesurée plutôt que de considérer les champs comme interchangeables.

### Diagnostic

Utilisez **Défauts** pour les analyses de module et la mémoire des défauts. **Tests des actionneurs** est une vue distincte pour le calculateur moteur connecté ; le module sélectionné sous Défauts ne modifie pas la cible de l'actionneur. Les deux vues conservent la police et l'échelle d'affichage normales de l'application.

1. Laissez l'option **Connexion directe** désactivée et connectez-vous via la ligne K normale.
2. Sélectionnez **Scanner le véhicule** pour un scan d'identification en lecture seule des six adresses de modules vérifiées. L'OBD de la cabine peut ne présenter que les modules de groupe motopropulseur ; utilisez le connecteur de diagnostic BMW à 20 broches si nécessaire.
3. Sélectionnez le module correspondant. Pour la mémoire de défaut ABS/contrôle de traction ou de transmission automatique, sélectionnez le profil système exact installé. Si aucun profil intégré ne correspond, la lecture et la suppression des défauts restent indisponibles plutôt que d'utiliser une structure de données supposée.
4. Sélectionnez **Lire les défauts**, puis examinez le code, la référence, le système, le statut, la description et les détails du défaut sélectionné. Le premier défaut est sélectionné automatiquement ; son **Données figées** apparaît en premier dans le volet des détails, suivi des détails du défaut. Sélectionnez une autre ligne pour l'examiner, et faites défiler le volet ou faites glisser son séparateur pour plus d'espace. Pour le DME, choisissez la mémoire **Mémorisé** ou la mémoire **Secondaire**. Le même défaut peut apparaître dans les deux ; la mémoire ombre inclut également les défauts avant qu'ils n'atteignent le seuil d'enregistrement de l'ECU. Les enregistrements pris en charge incluent la fréquence, les conditions et les valeurs d'instantané décodées.
5. Sélectionnez **Exporter vers Texte** lorsqu'un enregistrement de service est requis.
6. Enregistrez le rapport de défaut et corrigez la cause avant de **Effacer les défauts**. Sur MS42/MS43, l'effacement des défauts moteur lit à la fois la mémoire enregistrée et la mémoire de sauvegarde et indique le nombre de défauts restants dans chacune. Sur MS41, la confirmation de lecture vérifie la mémoire enregistrée. Une confirmation de lecture infructueuse laisse le résultat non vérifié. Pour les autres modules, relisez les défauts pour confirmer l'effacement.

**Copier les informations du calculateur** et **Exporter les informations du calculateur…** dans l'onglet Informations du calculateur, permettent d'exporter les champs d'identification affichés et la réponse d'identification brute, avec un horodatage de rapport en UTC.

Sous **Tests des actionneurs**, sélectionnez directement la sortie nommée. MS41.0 offre 12 tests ; MS41.1/.2/.3 offre 17. MS42/MS43 liste ses propres sorties prises en charge. Gardez le contact mis et le moteur arrêté, sauf si le bouton est marqué **Moteur en marche** (VANOS et volet d'échappement). L'application vérifie le régime moteur avant de démarrer. La disponibilité des sorties dépend également de l'équipement du véhicule et de la configuration du calculateur.

Les tests s'exécutent pendant un maximum de cinq secondes après la demande, ou jusqu'à ce que **Arrêter le test** soit sélectionné. L'application termine la session de test du calculateur avant de permettre une autre opération. Si le calculateur ne confirme pas la finalisation, **Réessayer l'arrêt** reste disponible et les autres tâches du calculateur restent bloquées. La fermeture de la fenêtre demande un arrêt et attend la finalisation. Si la communication ne peut pas être rétablie, éteignez l'allumage du calculateur et utilisez la confirmation explicite de Fermer/Déconnecter pour quitter la session non confirmée.

Une réponse du calculateur ne vérifie pas le composant physique. Certaines sorties des modèles ultérieurs peuvent renvoyer un résultat ambigu, même lorsqu'elles sont activées ; l'application affiche un avertissement explicite pour vérifier si la sortie a répondu au lieu de signaler un test de composant réussi.

Sous **Irrégularité de rotation**, sélectionnez **Démarrer la surveillance** lorsque le moteur est en marche. MS41.0/.1/.2/.3 utilisez le test du système de irrégularité de rotation. MS42/MS43 lit passivement les valeurs de irrégularité de rotation prises en charge au lieu de lancer ce MS41 test. Les **diagrammes en boîte** comparent les six cylindres sur une échelle partagée et symétrique centrée sur zéro, en utilisant les 30 dernières secondes de lectures valides. Chaque boîte couvre le quartile central 50% avec une ligne à la médiane. Les "moustaches" s'arrêtent aux lectures les plus éloignées, sans dépasser 1.5 largeurs de boîte à partir de chaque bord de la boîte ; les points indiquent les lectures qui dépassent ces limites. Un marqueur distinct affiche la valeur actuelle. Chaque ligne indique le nombre d'échantillons ; si moins de quatre lectures sont disponibles, l'affichage indique **Collecte**. **Tendance** affiche les mêmes lectures au fil du temps. Le changement de vue conserve la capture. L'échelle s'étend si nécessaire et se réinitialise lorsque une nouvelle session de surveillance est démarrée.

Les valeurs conservent les mesures signées et sans unité du calculateur : les valeurs positives et négatives apparaissent de part et d'autre de zéro, sans conversion d'affichage de la valeur absolue. Un tiret indique une valeur indisponible ; zéro et moins un peuvent être des mesures valides. Les étiquettes de temps enregistrent le moment où l'application a lu les valeurs, et non le temps de calcul interne du calculateur. Les lectures manquantes laissent des lacunes dans le graphique et sont exclues des statistiques des boîtes. Les boîtes conservées sont marquées comme historiques lorsque la valeur actuelle n'est pas disponible ; elles n'impliquent pas une mesure actuelle.

Arrêtez l'acquisition des données en direct avant de démarrer le test de "Roughness" (irrégularités), et arrêtez le test de "Roughness" avant de démarrer l'acquisition des données en direct. Ils partagent la connexion au calculateur et ne peuvent pas fonctionner simultanément. **Arrêter** termine la session de surveillance active, efface les valeurs actuelles et conserve les données enregistrées. Si le calculateur ne confirme pas l'arrêt, sélectionnez **Réessayer l'arrêt** avant toute autre opération sur le calculateur. La fermeture ou la déconnexion attend la finalisation des opérations ; si la communication ne peut pas être rétablie, éteignez le contact du calculateur avant d'accepter la confirmation explicite de la déconnexion.

### Données en temps réel

Choisissez les canaux avant **Démarrer l’acquisition**. La sélection contrôle les lectures du calculateur, les colonnes CSV et les trois vues : **"Valeurs"**, **"Graphiques"** et **"Instruments"**. Des lectures de validité obligatoires peuvent accompagner les valeurs sélectionnées. La sélection est verrouillée pendant l'acquisition afin que le schéma CSV reste fixe. L'enregistrement CSV activé écrit la session dans le répertoire de l'application `logs/`.

Les canaux sélectionnés que le calculateur ne peut pas actuellement fournir restent visibles avec une brève explication à la place de la valeur. Ils sont exclus de l'acquisition et de la sortie CSV. La disponibilité est vérifiée à nouveau lorsque la prochaine capture commence.

Les favoris utilisent des identifiants de paramètres stables et sont enregistrés séparément pour chaque identifiant ECU précis, variante de programme et définition de logger. Les favoris définis par groupe survivent aux mises à jour ; les favoris importés en XML sont liés au contenu du fichier. En l'absence de sélection enregistrée, les trois premiers canaux disponibles sont sélectionnés. **Aucun** canal n'est sélectionné tant que vous ne choisissez pas à nouveau les canaux.

La première ligne regroupe les commandes de l'enregistreur/fichier, l'intervalle et le mode, et **Enregistrer au format CSV**. **Démarrer l’acquisition** et **Arrêter** restent à droite. Ouvrez **Enregistreur : Intégré / Importé** pour examiner la définition actuelle, **Importer XML…**, ou **Utiliser l'intégrée**. Le nom et le chemin complets de la définition sont disponibles au survol. Modifiez les définitions lorsque l'acquisition est arrêtée. L'enregistreur actif fournit les canaux, le décodage et l'échelle pris en charge ; les profils intégrés incluent le micrologiciel actuel et les corrections. Le **débit maximal** (0 ms) est la valeur par défaut et n'ajoute aucun délai artificiel ; l'intervalle est enregistré entre les sessions. Vous pouvez également définir 100-5000 ms. Le nombre d'échantillons/s affiché utilise les temps de fin exacts des trois dernières secondes, sans tenir compte de la configuration initiale. Il reste à zéro jusqu'à ce que deux échantillons soient terminés et revient à zéro si l'acquisition est interrompue ou s'arrête.

Sur **MS41**, Telegram regroupe les canaux sélectionnés et leurs données de validité requises. Les octets de RAM qui se chevauchent sont lus une seule fois ; les octets adjacents sont regroupés en lectures de mots alignées lorsque cela est possible. Un paquet de configuration contient jusqu'à 49 entrées octet/mot. Les données restantes utilisent des lectures de RAM groupées dans le même cycle. Le mode Standard DS2 utilise des lectures de RAM groupées pour la sélection. Le mode Automatique compare les plans, en choisissant moins de transactions répétitives, puis moins d'octets, et permet un repli sur le mode Standard si la configuration échoue.

Sur **MS42/MS43**, un télégramme configuré prend en charge jusqu'à 24 descripteurs de mesure pris en charge. Les canaux restants utilisent les groupes de mesure fixes du calculateur ; le mode Standard utilise ces groupes pour la sélection. Le mode Auto compare les nombres de transactions et utilise les groupes fixes lorsque ceux-ci sont plus efficaces ou lorsque la configuration du télégramme échoue. La disponibilité du télégramme dépend des canaux sélectionnés et d'un profil correspondant. Le bouton **Aucun** sélectionne aucun canal sur les deux familles.

Le taux d'échantillonnage réel dépend du calculateur, de l'adaptateur et des canaux sélectionnés. Le taux affiché décrit les échantillons terminés plutôt qu'un taux de transfert promis.

Le premier échantillon enregistré correspond au temps zéro, tant dans le graphique que dans le fichier CSV. La détection et la configuration initiales du programme se produisent avant ce point de départ. Lorsque **Suivre les dernières données** est activé, les graphiques affichent une fenêtre de 0 à 30 secondes, puis font défiler les 30 dernières secondes. Les boutons **Temps +**, **Temps -** et **Ajuster l’échelle de temps** n'apparaissent que dans les graphiques et modifient l'axe temporel. Ils ne modifient pas les tailles des éléments. Les commandes manuelles de la durée désactivent "Suivre les dernières données" ; réactivez-la pour revenir au dernier échantillon enregistré. Les journaux importés utilisent la plage enregistrée.

La définition intégrée inclut **Irrégularité de rotation du cylindre 1** à **Irrégularité de rotation du cylindre 6** pour les ID de programme MS41.0/.1/.2/.3 pris en charge. Lorsqu'ils sont sélectionnés, ces canaux utilisent des lectures RAM ordinaires et rejoignent le même échantillon de données en direct et la même ligne CSV que les autres paramètres. Ils ne déclenchent jamais le test système BMW. Les valeurs non valides, dues au fonctionnement du moteur ou à des conditions de test, laissent les valeurs vides ; les valeurs signées et zéro sont conservés. Une session de banc avec le moteur arrêté affiche donc une irrégularité de rotation vide, même si la commande de diagnostic renvoie des mots stockés remplis de zéros. Le mode Telegram inclut les valeurs de irrégularité de rotation sélectionnées et leurs données de validité dans son lot, lorsque l'espace le permet, et les octets restants sont lus dans le même cycle d'acquisition. La sélection de plus de données prend du temps sur le bus et peut réduire la fréquence d'échantillonnage.

Utilisez la recherche de canal pour trouver les valeurs avant la capture. Déplacez le curseur d'échantillon, zoomez ou faites défiler pour examiner une capture. La vue en direct conserve les derniers 5,000 échantillons ; l'enregistrement CSV activé enregistre la session complète. **Ouvrir CSV…** ouvre un fichier journal enregistré dans le même visualiseur. Les valeurs indisponibles restent indisponibles. La barre d'état en bas de l'écran affiche le mode de capture, le taux d'échantillonnage et l'état CSV ou le nom de fichier. Les captures arrêtées affichent leur résultat à cet endroit ; les échecs conservent un préfixe **Erreur** visible. Passez le curseur sur la barre d'état pour afficher les messages complets, les noms de fichiers et la note concernant la conservation de l'historique. Les lectures du calculateur et les écritures CSV s'exécutent dans un processus en arrière-plan. Les mises à jour de l'affichage s'effectuent à un rythme allant jusqu'à cinq rafraîchissements par seconde, indépendamment de l'acquisition ; seuls les graphiques et les instruments visibles sont affichés.

Dans **Instruments**, choisissez **Jauge**, **Numérique** ou **Diagramme en boîte** pour chaque paramètre numérique. Combinez librement les représentations, y compris pendant l'acquisition. Le texte et les états marche/arrêt restent numériques. Chaque carte conserve la même taille et les couleurs de canal existantes ; **Réduire**, **Agrandir** et **Ajuster au panneau** modifient uniquement la taille de la carte. Adapter au panneau choisit la plus grande des quatre tailles lisibles qui s'adapte, y compris une taille extra-petite pour plus de canaux. Les sélections "Plus grand" restent défilables. La taille est mémorisée lors des redémarrages. Les options d'affichage par canal utilisent la même portée de calculateur, de programme et de définition de logger que les favoris de canal, y compris la conservation des choix pour les paramètres temporairement indisponibles.

Les cartes numériques affichent la valeur actuelle et les valeurs min/max depuis l'acquisition, ou **Réinitialiser les minima et maxima**. La réinitialisation est disponible pour l'échantillon le plus récent et ne modifie pas l'acquisition ni le fichier CSV. Lors de l'examen de l'historique, les valeurs min/max utilisent les échantillons conservés à partir du curseur, après la dernière réinitialisation. Les jauges conservent les plages définies par le logger, lorsque cela est possible ; les autres jauges numériques affichent explicitement **Plage automatique**, en fonction des échantillons récents.

Les diagrammes en boîte résument les échantillons valides des 30 dernières secondes, en utilisant le curseur sélectionné : la boîte représente les 50% centraux, sa ligne est la médiane, les barbes s'étendent jusqu'aux derniers points dans un intervalle de 1.5 fois la largeur de la boîte, et les points indiquent les valeurs aberrantes. Un losange blanc indique l'échantillon actuel. Jusqu'à ce que quatre échantillons valides soient reçus, la fenêtre affiche le point actuel et le nombre d'échantillons sans dessiner la boîte des quartiles. Les valeurs manquantes ne deviennent jamais des zéros. La irrégularité de rotation utilise par défaut les diagrammes en boîte ; les six cylindres partagent une échelle centrée sur zéro. Les paires de bancs de correction du carburant partagent également des échelles centrées sur zéro. Ces affichages réutilisent les valeurs capturées et ne génèrent aucune requête supplémentaire au calculateur.

Les canaux disponibles incluent le cycle de purge EVAP, les tensions d'entrée avant O2 et MAF, et les états de fonctionnement tels que papillon fermé, charge partielle/pleine, coupure de carburant en décélération et démarrage du moteur. Sur MS41.3, l'outil vérifie le drapeau de large bande en fonctionnement une seule fois lorsque la surveillance commence. Si activé, les canaux disponibles incluent la AFR réelle, la AFR cible, la tension d'entrée de large bande configurée, l'entrée sélectionnée et le statut d'émulation à bande étroite.

Pour MS41.0, MS41.1, MS41.2 et MS41.3, les données en direct identifient le programme d'arrêt du moteur installé et la disposition de la RAM une seule fois au démarrage de la surveillance. Une fois reconnu, il expose les paramètres de calibration autonomes, les entrées physiques et les requêtes indépendantes. Les paramètres de Launch Control et l'état d'armement nécessitent également un programme de "hook" de Launch Control installé. Les paramètres de Launch Control incluent la polarité de l'embrayage, le régime de coupure progressif et brutal, le régime d'armement et la vitesse maximale, la position du papillon (TPS) minimale, l'hystérésis de l'allumage et le temps d'allumage fixe (IPW). Lorsque l'identité du programme est absente ou indisponible, ces lignes spécifiques au patch restent masquées. Le marqueur d'exécution reste un statut sélectionnable distinct, et non une preuve d'installation. Les versions actuelles exposent également leurs paramètres de plage de calage et d'angle, les indicateurs de récupération en attente et le dernier état/source de calage publié. Les valeurs **"Off"** et les angles invalides restent des étiquettes et ne sont pas affichés comme des angles réels. L'état de calage publié décrit la décision du firmware ; il ne s'agit pas d'un calage d'allumage physique mesuré. Les corrections de carburant natives, l'état de la sonde lambda, l'état du limiteur d'origine et les canaux de chauffage pris en charge restent disponibles avec le firmware d'origine. Les canaux natifs et les canaux spécifiques au patch sélectionnés partagent le même plan de lecture et l'échantillon CSV complet. Les valeurs `O2 Heater Front/Rear` représentent le cycle de service du chauffage, et non le temps d'allumage de la bobine. Les champs du chauffage arrière et du moniteur lambda brut sont omis sur les versions du firmware où les définitions du logger ne fournissent pas d'adresse valide.

Sur MS41.3, l’enregistreur affiche également les indicateurs de défaut du débitmètre (MAF) et d’activation manuelle du mode AlphaN. **Révision du système de sécurité AlphaN** identifie une installation complète de la version V3 ou V4. Lorsque l’une de ces versions est détectée, les canaux de charge moteur étendue et de MAF/modèle sont disponibles sur les configurations qui fournissent des mesures valides avec l’échelle de charge requise. Un indicateur de défaut du débitmètre ne suffit pas à confirmer que le correctif de secours est actif.

La couverture de diagnostic active suit les chemins de surveillance présents dans chaque firmware : MS41.0 protège la régulation lambda, la tension O2, et la routine partagée contenant la détection de irrégularité de rotation/ratés par cylindre, ainsi que les diagnostics des bobines/résistances. Les descripteurs DTC (Diagnostic Trouble Codes) par défaut identifient les codes de bobine 29/31/30/3/1/2 et le code de résistance de retour 56, mais ne contiennent pas de descripteurs DTC dédiés par cylindre 238-243. La routine de protection partagée contourne le détecteur et les appels de diagnostic en aval lors d'une interruption intentionnelle ; aucun chemin DTC synthétique 238-243 n'est ajouté. MS41.1 et MS41.2 protègent également les chemins arrière O2, du catalyseur et de ratés ; MS41.3 protège les chemins avant/arrière O2, du catalyseur, de ratés et des bobines/résistances. L'exécution exacte par octet hors ligne vérifie les descripteurs et le chemin de publication natif du gestionnaire de défauts. Les diagnostics électriques O2-heater restent actifs sur toutes les versions.

Les données en direct sont en lecture seule en ce qui concerne la mémoire flash.

<!-- pagebreak -->

## Codage et conversion de transmission guidée

### Codage des modules du véhicule

**TRÈS EXPERIMENTAL - NE PAS UTILISER JUSQU'À CE QUE DES TESTS SUPPLÉMENTAIRES SOIENT EFFECTUÉS.** La même mise en garde s'applique à la conversion guidée de la transmission. Conservez la configuration d'origine et une méthode de récupération appropriée avant de modifier un module.

La programmation des modules nécessite le mode K-Line normal ; l'accès direct ne permet d'atteindre que le calculateur moteur.

1. Choisissez le châssis du véhicule et le module, puis sélectionnez **"Lire les paramètres"**.
2. L'application identifie la version de codage connectée et expose uniquement un profil intégré exact. Une version de module inconnue reste indisponible.
3. Modifiez uniquement les paramètres connus. **Afficher les options avancées** révèle les paramètres spécifiques à l'équipement et les références ; cela n'active pas l'édition des octets bruts.
4. Sélectionnez **Écrire les modifications** et examinez les valeurs exactes de l'ancienne version vers la nouvelle version, ainsi que le message concernant la tension de la batterie.
5. Maintenez le contact sur ON et le moteur sur OFF pendant l'écriture. Une opération réussie relit le module et les paramètres décodés doivent correspondre. Coupez le contact avant de tester le changement.

### Conversion guidée de la transmission

Les profils exacts E36/E39/E46 pris en charge sont vérifiés individuellement. La conversion complète E53/Z3 et les combinaisons de donateurs non répertoriées restent indisponibles.

La vérification de compatibilité est en lecture seule. Elle n'accepte qu'une combinaison exacte de châssis, de calculateur moteur, de commande de véhicule, de module installé et de calculateur de transmission ; un état non résolu ou conflictuel interrompt l'opération avant l'écriture.

1. Connectez-vous via la ligne K normale, choisissez **Transmission manuelle** ou **Transmission automatique**, et sélectionnez **Vérifier la compatibilité**.
2. Consultez chaque propriétaire signalé, chaque avertissement, chaque raison de blocage et chaque modification planifiée. Effectuez les travaux mécaniques de transmission et de câblage avant de continuer.
3. Sélectionnez **Je confirme que le remplacement physique de la transmission est terminé et que le véhicule est garé en toute sécurité**, puis sélectionnez **Convertir en Manuel** ou **Convertir en Automatique**.
4. Maintenez le contact sur ON et le moteur sur OFF jusqu'à ce que l'application demande explicitement un cycle. Avant la première écriture de module, l'application archive de manière permanente l'état précédent autorisé et démarre un journal de récupération. Chaque module écrit est relu avant que le flux de travail ne progresse.
5. Lorsque vous y êtes invité, coupez le contact, attendez au moins 10 secondes, puis remettez le contact avec le moteur arrêté.
6. Confirmez le cycle terminé et sélectionnez **Vérifier la conversion**. La vérification finale lit indépendamment chaque module modifié et l'enregistrement de transmission DME applicable.

Si une conversion est interrompue, ne démarrez pas un nouveau plan. Utilisez **Récupérer la conversion interrompue...** pour charger l'enregistrement local vérifié et soit terminer la configuration cible examinée, soit restaurer le codage original archivé. Si le résultat de la transmission de l'enregistrement du DME n'est pas résolu, maintenez le contact sur ON et utilisez la procédure de récupération guidée ; aucun succès ni rollback n'est supposé.

<!-- pagebreak -->

## Adaptations

![Exemple d'onglet Adaptations](images/adaptations.png)

Pour MS42/MS43, la vue initiale **Not read** est vide jusqu'à ce qu'une lecture réussie soit effectuée. Seules les valeurs apprises mappées et les groupes de réinitialisation pris en charge sont proposés. Les valeurs inconnues ou indisponibles ne sont pas remplacées par des zéros. Une fois que l'ECU accepte une réinitialisation, l'application relit les mesures. Si la lecture échoue, elle efface les anciennes valeurs et signale que la réinitialisation a été acceptée et que les nouvelles valeurs ne sont pas disponibles.

Pour MS41, **Lire les adaptations** lit les valeurs de carburant stockées, la position du papillon et les six tableaux d'adaptation de cliquetis de 16 par 4 à partir de l'ECU moteur connecté. L'identifiant ECU précis doit avoir des mappages d'adresses et d'axes ; l'opération s'arrête lorsque ces mappages ne sont pas disponibles au lieu de les estimer. Les valeurs de carburant sans mappage précis restent affichées comme `-`. Les tableaux de cliquetis utilisent des colonnes de charge, des lignes de RPM et des degrés de correction.

**Réinitialiser les adaptations** cette action modifie l'état du calculateur et nécessite une confirmation. MS41.0 offre uniquement **Toutes les adaptations**. MS41.1/2/3 offrent **Toutes les adaptations**, **Adaptation au ralenti**, **Adaptation anti-cliquetis**, **Adaptation lambda / correction du mélange**, ou **Adaptation de l'accélérateur**. Le calculateur réapprend les valeurs sélectionnées lors des opérations suivantes. Après la réinitialisation, l'outil relit les valeurs. Si cette opération de rafraîchissement échoue, l'affichage précédent est effacé et un message indique que les valeurs rafraîchies ne sont pas disponibles.

<!-- pagebreak -->

## Données ECU - MS42/MS43

L'onglet passe de **EEPROM** à **Données du calculateur** ; les commandes **EEPROM** pour MS42/MS43. MS41 restent disponibles lors du travail avec MS41..

**Lire l'identification / l'historique** lit l'identification, le VIN, l'ISN et l'historique de programmation via le diagnostic normal. **Charger le rapport** et **Enregistrer le rapport** ouvrent et enregistrent ce rapport. Cette opération ne lit pas toute la mémoire de stockage.

Le sélecteur de mémoire a des choix de stockage distincts :

| ECU | Mémoire | Objectif |
| --- | --- | --- |
| MS42 | Journal de la mémoire Flash, 16 KiB | Valeurs apprises enregistrées et enregistrements de diagnostic |
| MS43 | Mémoire EEPROM, 2 KiB | EEPROM série, l'octet de poids faible est stocké en premier |
| MS43 | Banques de mémoire Flash, 16 KiB | Stockage brut dont l'utilisation opérationnelle n'a pas encore été vérifiée |

**Lire le journal Flash**, **Lire la mémoire EEPROM** ou **Lire les banques Flash** utilise le lecteur RAM correspondant lorsqu'il est disponible. Les lectures Flash peuvent revenir à la configuration d'usine DS2 ; la MS43 mémoire EEPROM n'a pas de retour à la configuration d'usine DS2 pour la lecture. Une sauvegarde de banque Flash contenant des octets FF n'est pas une sauvegarde de la mémoire EEPROM.

**Inspecter / Modifier la sauvegarde** affiche les champs décodés, les contrôles et les octets bruts. Les valeurs établies ont des unités et des noms ; les champs inconnus restent bruts ou en lecture seule. Une calibration correspondante est nécessaire pour les champs et les axes de table dépendants de la calibration. L'éditeur prend en charge l'annulation/la refaire, les comparaisons et la réparation explicite des contrôles sélectionnés. Le défilement avec la molette de la souris ne modifie pas les valeurs.

Appliquez les modifications à la sauvegarde chargée, puis utilisez **Enregistrer la sauvegarde chargée** pour les conserver. **Restaurer la sauvegarde chargée** est une écriture confirmée avec relecture. Si l'opération est interrompue, utilisez **Réessayer la restauration de la sauvegarde** tant que la session est disponible. La programmation ordinaire et la greffe d'identité n'effectuent pas cette restauration. La mémoire sélectionnée et la sauvegarde chargée sont étiquetées indépendamment.

<!-- pagebreak -->

## EEPROM - MS41

![Espace de travail de la mémoire EEPROM](images/eeprom.png)

L'onglet EEPROM fonctionne avec une image physique de 512 octet, affichant le contenu de la mémoire 24C04. Le chargement d'un fichier ou d'une `EEPROM` entrée depuis Bins remplace cette image cible ; aucune de ces actions n'écrit sur le matériel.

> [!DANGER]
> N'écrivez pas de miroir RAM en direct court, complété à 512 octets, d'une capture uniforme corrompue, ou d'une image dont la disposition exacte de MS41 est inconnue. Les données EEPROM peuvent contenir l'identité et la configuration du véhicule ; conservez les captures privées.

### Charger et inspecter une image

1. Sélectionnez **Ouvrir le fichier EEPROM...**, ou sélectionnez une entrée `EEPROM` dans **Fichiers BIN** et choisissez **Ouvrir dans > EEPROM**.
2. Confirmez la disposition MS41 détectée. Si elle n'est pas résolue, activez **Surcharge manuelle** et sélectionnez la disposition de programme MS41.0, MS41.1, MS41.2 ou MS41.3 exacte avant de modifier ou d'écrire.
3. Sélectionnez **Afficher / Modifier...**. La vue **Décodée** fournit des catégories, une recherche, des modifications manuelles et des cellules d'apprentissage de la détonation. Les modifications avancées nécessitent un déverrouillage explicite. **Hexadécimal** conserve l'édition d'octets experte, désactivée par défaut. Annuler et Refaire s'appliquent à la version actuelle.
4. Les vérifications des enregistrements modifiés utilisent le propriétaire partagé de la mémoire EEPROM. **Réparer les vérifications sélectionnées** est une action distincte et confirmée pour les enregistrements invalides sélectionnés ; la réparation ne valide pas leur contenu. **Comparer le fichier…** affiche les modifications nommées et brutes. Un fichier BIN optionnel fournit les axes de détection de cliquetis vérifiés via la définition de calibration active.
5. Sélectionnez **Appliquer les modifications**, examinez les différences et confirmez pour renvoyer l'image modifiée à l'onglet EEPROM. Cela met à jour uniquement la cible affichée ; cela n'écrit pas dans le matériel.
6. Utilisez **Enregistrer une copie...** lorsque vous avez besoin d'une copie supplémentaire hors ligne.

<!-- pagebreak -->

### Agent du calculateur

L'ECU Agent nécessite un programme MS41.0-MS41.3 connecté et reconnu, avec son entrée Soft-BSL correspondante installée et une preuve d'identification active.

1. Sélectionnez **Lire EEPROM...**. Une capture stable de 512 octets est archivée dans Bins avant qu'une copie externe supplémentaire ne vous soit proposée.
2. Charger ou modifier la cible exacte et vérifier que sa disposition sélectionnée correspond au programme connecté.
3. Sélectionnez **Écrire l'image chargée...**, examinez la source et la disposition, puis saisissez `WRITE EEPROM`.
4. L'outil enregistre une image "avant" immuable, compare avant d'écrire, écrit uniquement les octets modifiés avec des vérifications d'enregistrement, et nécessite une lecture complète et exacte de l'appareil. Si la mémoire EEPROM correspond déjà, aucune écriture n'est envoyée.

Si une écriture devient incertaine, maintenez le contact sur ON et ne déconnectez pas l'adaptateur. Sélectionnez **Résoudre l'écriture en cours...**. La session conservée interroge d'abord l'état actuel ; si des opérations préparées doivent être effectuées, elle demande `RESUME EEPROM`. Après la résolution, effectuez et enregistrez une nouvelle lecture complète avant tout autre changement.

### CH341A Programmeur

Déconnectez la session du calculateur et laissez le calculateur hors tension et isolé.

1. Sélectionnez **Détecter CH341A**. La détection énumère les périphériques USB ; elle ne lit pas la mémoire EEPROM.
2. Sélectionnez **Lire EEPROM...** pour obtenir et archiver une capture complète et stable de l'appareil.
3. Charger ou modifier la cible prévue et confirmer sa disposition exacte.
4. Sélectionnez **Écrire l'image chargée...** et saisissez `WRITE EEPROM`. La même session de programmation effectue une pré-lecture stable, enregistre l'image précédente, écrit uniquement les octets modifiés et vérifie l'intégralité de la cible.
5. **Récupération du calculateur avec "seed"...** est disponible uniquement pour la capture vérifiée affichée, lorsque son indicateur est valide. **Restauration de l'état "pre-seed"...** utilise uniquement les octets originaux exacts capturés par cette opération "seed" ; elle ne les devine jamais.

Après avoir reconnecté le programmeur ou redémarré l'application, détectez et lisez à nouveau la mémoire EEPROM. La restauration ne devient disponible que lorsque l'image originale enregistrée exacte est trouvée ; les sauvegardes manquantes ou conflictuelles restent bloquées.

Après un résultat d'écriture CH341A incertain, effectuez et enregistrez une nouvelle lecture complète avant toute autre modification.

<!-- pagebreak -->

## Fichiers hors ligne, conversion et fichiers Bins

### Analyseur de ROM

Chargez un fichier BIN complet ou de calibration pris en charge pour inspecter sa taille, l'identité du calculateur/logiciel, le VIN, les sommes de contrôle et les informations de définition correspondantes. Aucune connexion au calculateur n'est requise. MS42/MS43 utilise des définitions XDF correspondantes ; MS41 utilise son format XML.

Pour activer la correspondance des paramètres :

1. Sélectionnez **Charger la définition...** et choisissez une définition XML MS41 correspondante ou une définition MS42/MS43 XDF.
2. L'outil valide la définition et la copie dans le registre spécifique à l'utilisateur.
3. Utilisez la liste **Définition** pour basculer entre les définitions enregistrées. La sélection est conservée lors des redémarrages de l'application.
4. Sélectionnez **Supprimer** pour supprimer uniquement la copie enregistrée. La définition originale n'est jamais modifiée.

Si un nom de fichier importé existe déjà avec un contenu identique, la copie existante est sélectionnée. Si le contenu diffère, l'outil vous demande si vous souhaitez remplacer la copie enregistrée. Le processus de flashage et de lecture ne dépendent pas des définitions de ROM Analyzer.

![Exemple d'analyseur de ROM](images/rom-analyzer.png)

Sélectionnez **Ouvrir dans une fenêtre...** dans la section Paramètres pour obtenir un tableau plus grand et redimensionnable. La fenêtre détachée reste sans mode, possède son propre filtre et un contrôle uniquement pour les valeurs scalaires, prend en charge le tri des colonnes et se met à jour automatiquement lorsque le fichier BIN chargé ou la définition sélectionnée change.

![Fenêtre des paramètres de l'analyseur ROM détaché](images/rom-analyzer-parameters.png)

Arrêtez si l'analyseur signale une combinaison de programme/étalonnage hybride. Une image hybride peut contenir du code et de l'étalonnage provenant de différentes variantes MS41 et est bloquée pour une programmation normale.

### Partielle / Complète

- **Conversion de la pleine capacité à la capacité partielle :** extrait 24 KiB de MS41, 32 KiB de MS42 ou 64 KiB de MS43, en utilisant la structure familiale correspondante.
- **Partiel vers Complet** remplace la calibration dans une base complète sélectionnée.
- Les conversions de variantes préservent ou remplacent l'identité uniquement selon le flux de travail explicite. La même politique de conversion s'applique à MS41.0, MS41.1, MS41.2 et MS41.3..

<!-- pagebreak -->

### Fichiers BIN

Les catalogues de fichiers contiennent les fichiers créés par les lectures, les sauvegardes et la composition de correctifs. Les entrées incluent la variante disponible, le type, les métadonnées VIN/CAL, les notes et la source. Utilisez des notes descriptives et conservez une image originale en bon état séparément des images modifiées ou corrigées. Les fichiers nouvellement catalogués enregistrent également une identité SHA-256 afin qu'un fichier remplacé ou modifié en externe puisse être identifié ultérieurement.

La barre d'outils compacte affiche les options Import, Sauvegarde du calculateur, Comparer et Flasher. **Ouvrir** regroupe les fonctions Réglage, BSL-Unbricker, Correctifs, Configuration du calculateur et Destinations EEPROM. Utilisez le filtre de dossier et **Organiser > Nouveau dossier…**, **Renommer l'image…** et **Déplacer vers le dossier…** pour organiser les images. Les dossiers sont de véritables répertoires situés sous les sauvegardes. Les opérations de déplacement et de renommage préservent les métadonnées lorsque la correspondance des fichiers est claire ; les noms de fichiers conflictuels ne sont pas écrasés. **Parcourir > Actualiser** détecte également les fichiers pris en charge gérés en dehors de l'application. Sous **Parcourir**, **Parcourir les journaux…** et **Parcourir les fichiers de récupération…** affichent des structures de fichiers avec filtrage des noms de fichiers, copie d'exportation et accès au dossier natif ; les journaux CSV complets s'ouvrent dans le visualiseur intégré.

**Ouvrir dans > Suite de réglage** nécessite une installation de la BimmerStein Suite de réglage compatible et est désactivé lorsqu'elle est absente ou nécessite une mise à jour. Le bouton "Lancer" vérifie l'installation et valide le fichier Bin sélectionné. Il crée une copie modifiable dans `editor/`, en conservant le fichier original catalogué inchangé. Importez le résultat après l'avoir enregistré dans la Suite de réglage.

Sélectionnez exactement deux entrées et choisissez **Comparer** pour obtenir un rapport en lecture seule de leur identité SHA-256, des variantes de programme/étalonnage, de l'état de la somme de contrôle, des correctifs installés, du nombre d'octets modifiés et des plages d'adresses modifiées. Lorsque vous comparez une ROM complète avec un réglage, le rapport indique que la comparaison est limitée à l'étalonnage. Les nombres d'octets et les plages d'adresses couvrent l'étalonnage dans la structure de la famille. Les zones de démarrage et de programme sont exclues. Les entrées plus anciennes reçoivent une valeur de hachage de référence lors de leur premier chargement, après vérification de leur taille stockée ; cette valeur de référence ne peut pas prouver l'historique antérieur du fichier.

Pour deux entrées EEPROM, la fonction "Comparer" affiche les différences entre les champs décodés et les bytes bruts lorsque leurs structures connues correspondent. Les structures inconnues ou différentes sont comparées uniquement en tant que bytes bruts. MS42 16 KiB de mémoire volatile et MS43 2 KiB de mémoire EEPROM prennent également en charge la comparaison de champs nommés lorsque les deux fichiers identifient la même structure prise en charge. Pour MS43 16 KiB de mémoire flash volatile ou une structure ambiguë, le rapport affiche les modifications des bytes bruts.

Sélectionnez une entrée ROM complète compatible et choisissez **Correctifs** pour la charger dans l'onglet Correctifs. Vous pouvez enregistrer l'image modifiée au format Bins ou l'examiner pour un flash direct à partir de la mémoire.

Sélectionnez un réglage (tune) reconnu ou une entrée ROM complète et choisissez **Récupération BSL** pour charger l'image de référence et ouvrir cet onglet : MS41 utilise 24/256 KiB, MS42 utilise 32/512 KiB, et MS43 utilise 64/512 KiB. Cela prépare uniquement les commandes ; cela ne connecte pas, n'approuve pas de plan ni ne flash l'ECU. Le fichier sélectionne la famille et un réglage sélectionne la région du **calibration**. Examinez la famille et la région avant de continuer ; MS41 nécessite également la puce et la moitié physique correctes.

<!-- pagebreak -->

## Correctifs de firmware

![Sélection des correctifs avec l'état de maturité, d'installation et de validation.](images/patches.png)

L'onglet Patches charge une image de base compatible, vérifie les correctifs applicables, détecte les révisions déjà installées et obsolètes, valide les dépendances et les collisions de données, et recalcule les sommes de contrôle requises. Windows offre les mêmes actions de sortie pour les correctifs MS41 et les listes XDF MS42/MS43 importées.

Le pied de page affiche le nom de fichier de base et l'identité du programme/de la calibration ; survolez-le pour afficher le chemin complet et les détails. La progression de l'opération prend temporairement la priorité. Les avertissements hybrides restent au début du résumé.

Sélectionnez un fichier de correction modifiable et choisissez **Configurer**. **Configurer \*** indique les paramètres en attente. **Enregistrer dans Bins…** vous permet de nommer l'image dans le dossier **Patched** et de la définir comme base de travail. Après l'enregistrement, cliquez sur le nom du fichier pour sélectionner l'image dans Bins. **Flasher…** ouvre l'écran de vérification de l'écriture. **Exporter BIN…** enregistre une copie exacte de cette image à l'emplacement de votre choix.

Choisissez **"Flash sans sauvegarde…"** pour examiner une image temporaire. **"Exporter BIN…"** est également disponible lors de cet examen, même lorsque vous n'êtes pas connecté. L'exportation laisse l'examen ouvert. L'annulation vous ramène à vos modifications en attente. La poursuite utilise les contrôles d'écriture normaux du calculateur. Le flux de travail temporaire conserve les enregistrements de restauration XDF pour les images exportées ou soumises. La désélection d'un correctif annule ses paramètres en attente ; le chargement d'une autre base efface toutes les modifications en attente.

Les paramètres numériques utilisent des contrôles numériques. Vous pouvez saisir une valeur comprise dans la plage ; **Examiner les modifications** affiche la valeur arrondie. Le bouton **Conserver les valeurs par défaut**, **Automatique** ou **Zéro hérité** sélectionné conserve ce mode. "Conserver les valeurs par défaut" affiche la valeur de l'étalonnage chargé lorsqu'il s'agit d'une valeur scalaire fixe ; l'injection et la logique VANOS d'origine sont calculées par le calculateur. Désactivez le mode pour entrer une valeur personnalisée.

La liste affiche la version, la maturité, l'état d'installation, les avertissements de validation et de blocage de chaque correctif. **Détails** ajoute la description, l'ID, les dépendances et les exigences d'écriture du démarrage ; appuyez sur **Échap** ou cliquez en dehors pour la fermer. **Configurer**, **Retirer** et **Détails** restent dans la même position dans chaque ligne ; les actions indisponibles sont grisées.

### Statut et migration

- **Installé / Non installé** indique si la signature de cette révision est présente dans l'image chargée.
- **Maturité** enregistre le stade de la correction, notamment Expérimental, Bêta, Stable ou Déprécié. Les fonctions "Coupe d'allumage" et "Lancement Contrôlé" sont **HAUTEMENT EXPÉRIMENTAL** ; **-** indique qu'aucun niveau de maturité n'a été attribué.
- **Obsolète - à supprimer uniquement** identifie une révision historique conservée pour une détection et une suppression sécurisées. Les descripteurs obsolètes ne sont pas proposés pour une nouvelle installation.
- **Non testé / Nécessite un test** indique un test du véhicule incomplet ou une validation physique requise. **Testé** enregistre un test confirmé dans le cadre décrit dans la section **Détails**.
- **Émulateur vérifié**, **Testé sur banc** et **Testé sur véhicule** identifient la portée des tests enregistrés. Les résultats de l'émulateur ou du banc ne signifient pas une validation sur véhicule ; **Détails** conserve les notes de preuve complètes.
- Les correctifs de la zone de démarrage nécessitent un chemin de transfert capable de transmettre leurs octets.

Les nouvelles installations utilisent la coupure d'allumage V23 sur les quatre versions MS41 prises en charge. Le Launch Control utilise la V21 sur MS41.1 et la V20 sur MS41.0, MS41.2 et MS41.3. Sa sélection installe aussi la logique de coupure commune. Le limiteur indépendant peut rester désactivé. Retirez le Launch Control avant de retirer la coupure d'allumage.

Sur MS41.1, enregistrez les réglages, retirez l'ancienne version du Launch Control et installez la V21. Vérifiez ensuite les réglages. La V21 déplace le marqueur de version pour permettre une écriture complète par le DS2 d'origine. Pour ces deux correctifs, utilisez un outil qui écrit la zone étendue du programme. Un ancien outil peut omettre du code malgré une somme de contrôle valide.

V23 conserve le nombre d'échantillons de tension de la batterie lorsque la numérisation ADC redémarre. Il conserve le comportement de l'injecteur de V22 pendant la coupure de l'allumage et la correction du registre de vilebrequin V21. Après la libération, une impulsion déjà ouverte se termine à son échéance prévue. Une nouvelle injection principale utilise sa largeur de cylindre normale.

**Comportement de la révision précédente et historique des tests**

V21 attribue à chaque calcul d'angle final sa propre zone de registres, de sorte qu'une interruption du vilebrequin puisse mettre à jour le nombre de dents pendant que le calculateur effectue le calcul de l'avance à l'allumage. La version révisée de V21 vérifie la largeur d'impulsion fixe de l'injecteur par rapport au temps écoulé entre les démarrages sur le même injecteur. En fonctionnement séquentiel continu, cet intervalle correspond à deux révolutions du vilebrequin. Différents injecteurs peuvent être ouverts simultanément. Si une répétition précoce atteint un injecteur pendant son temps d'injection fixe, V21 ignore cette répétition et ferme l'injecteur à son temps initial. Après la fin de l'allumage, le début de l'injection suivante utilise la durée calculée par le calculateur, même si le prochain calcul de la quantité de carburant est toujours en cours. Si cette durée corrigée est nulle, V21 ignore le début et permet à toute impulsion déjà en cours de se terminer. Sur le chemin de démarrage normal, V21 enregistre l'horodatage de la dent au moment de l'interruption. Une deuxième dent peut alors rester en attente pendant que le calculateur programme l'injection et l'allumage pour la première. Une impulsion supplémentaire maintient la fonction de désactivation native liée à la dent du vilebrequin. Le diagnostic de la bobine suit également le cylindre dont l'échantillon de durée de combustion provient d'une étincelle omise, afin que les autres cylindres puissent toujours signaler des défauts. La version originale V21 limitait une impulsion à la durée entre les cylindres adjacents. Les deux correctifs sont **HAUTEMENT EXPÉRIMENTAL**. L'interruption de charge de bobine V20 pourrait retarder le démarrage du moteur si les cales sont trop rapprochées. V21 continue d'évaluer l'impact de cette interruption. Lors des essais sur émulateur, V21 correspondait à la broche de détection de cliquetis d'origine pour les ouvertures et fermetures de dents isolées. Lorsque plusieurs interruptions coïncidaient avec la publication de l'injection, la fenêtre s'ouvrait plus tard que prévu. La synchronisation sous charge reste un problème en suspens. Pendant l'acquisition, les interruptions d'arbre à cames et de vilebrequin peuvent demander l'activation d'un groupe de trois injecteurs. V21 ignore une demande de groupe de durée nulle et ferme un injecteur qui vient d'être activé si son délai d'exécution est déjà dépassé. Une deuxième requête standard étend l'impulsion pendant la phase du minuteur par défaut. Ceci est maintenu pour tous les décalages testés sur 64, MS41.0, MS41.1, MS41.2 et SS1v2.. Lorsqu'une impulsion de groupe valide est toujours en cours, une impulsion primaire fixe permet de la terminer à son délai initial. La T6 fonction de secours séparée peut toujours écraser un délai d'injection actif ou utiliser la largeur fixe précédente après la désactivation lors d'un test de calage forcé. Lors de la reproduction sur émulateur à 4 000 tours par minute, le retrait et la restauration des dents du vilebrequin ont révélé une V21 erreur de phase du vilebrequin. La V21 corrigée conserve le nombre de dents récupérées et reprend l'allumage et l'injection. En cas de perte de vilebrequin plus longue et de présence de l'arbre à cames, toutes les impulsions d'injection de secours 21 utilisent des largeurs normales. La synchronisation physique et le comportement du véhicule n'ont pas encore été vérifiés.

La stratégie de secours AlphaN V4 en cas de défaut du débitmètre (MAF) est disponible sur MS41.3. En cas de défaut confirmé, le moteur utilise la charge calculée par le modèle pendant que le diagnostic continue d’évaluer la mesure du débitmètre. La V4 utilise également l’axe de régime propre à la courbe de défaut du capteur de position du papillon (TPS). Des essais ciblés de la V4 ont été réalisés sur émulateur. La validation sur banc et sur véhicule reste à faire. Les installations complètes correspondant exactement aux versions V1, V2 ou V3 peuvent être mises à niveau vers la V4. L’outil de correction refuse les installations partielles ou mixtes.

Le pilote Flash AMD 29F V5, CalGuard V6, Soft-BSL, l'entrée V2 et le chargeur V12 ont un statut de validation **Testé** après confirmation du propriétaire. Ce statut s'applique aux configurations enregistrées ; consultez **Détails** pour connaître la portée du test. La coupure d'allumage V23 et le contrôle de lancement nécessitent toujours une validation du véhicule. Les résultats sur banc sont spécifiques au calculateur, à la mémoire flash et à la banque testés ; **Détails** enregistre cette portée. La suppression de CalGuard supprime également son temps d'attente au démarrage, tout en conservant Soft-BSL et le pilote flash.

### Mise à niveau des correctifs existants

Les versions antérieures compatibles peuvent être mises à niveau vers la paire actuelle d'allumage/de démarrage, tout en conservant leurs paramètres configurés. Vérifiez les deux configurations, les nouveaux contrôles et les dépendances avant de programmer. Une installation partielle ou incompatible doit suivre les instructions de suppression ou de récupération de l'application ; ne combinez pas de versions incompatibles.

Les versions obsolètes restent détectables pour la mise à niveau ou la suppression. Les instructions historiques ne sont pas la procédure d'installation pour la paire actuelle. La mise à jour de l'application seule ne modifie pas le firmware déjà installé dans un calculateur.

Les apprentissages et les observations affectés attendent les conditions de récupération natives et de nouveaux échantillons. Les défauts électriques, le comportement de secours, DTC100/DTC214, les preuves antérieures de ratés ou d'arrêts et les résultats du catalyseur terminés restent valides. Un seul code de diagnostic (DTC) ne permet pas d'identifier sa cause.

L'application d'un correctif expérimental nécessite une confirmation explicite. La validation hors ligne ne garantit pas un comportement sûr sur le moteur.

> [!DANGER]
> **RISQUE LIÉ À LA COUPE D'ALLUMAGE.** La coupe d'allumage reste expérimentale. Elle peut supprimer l'allumage alors que l'injection continue avec la largeur d'impulsion fixe d'origine ou configurée. Le carburant non brûlé peut endommager les convertisseurs catalytiques et les composants du pot d'échappement ; n'utilisez jamais cette fonction sur une voiture équipée de convertisseurs catalytiques. Ses protections de diagnostic et d'adaptation du carburant sont vérifiées octet par octet, mais ne sont pas validées sur véhicule.

### Définition de correctif regroupé

La version inclut `BimmerStein MS41 Patch Definitions.xml` en plus de l'exécutable. Chargez-le dans un éditeur de calibration compatible pour configurer les éléments ajoutés par les correctifs correspondants. Installez d'abord le correctif du firmware et vérifiez la variante du calculateur, l'ID de calibration et la révision du correctif. Une définition incorrecte peut exposer des tables incorrectes ou écrire dans les adresses de calibration incorrectes.

### Lancez l'armement et la désactivation

**Toujours (sans interrupteur)** considère l'entrée comme active tout en conservant les limites de vitesse et d'accélérateur. Il s'active uniquement en dessous de la vitesse d'activation, avec l'accélérateur à ou au-dessus de la position minimale. Une fois activé, le verrouillage reste actif pendant le déroulement jusqu'à ce que la vitesse atteigne la vitesse maximale ou que l'accélérateur descende en dessous de la position minimale ; relâcher l'embrayage maintient ce verrouillage pendant le déroulement. Relâcher un interrupteur physique met fin au calage fixe, même si le verrouillage du limiteur reste actif. Après le relâchement, il ne peut se réactiver qu'en dessous de la vitesse d'activation. La vitesse d'activation doit être d'au moins 1 km/h ; réglez-la sur 1 pour permettre l'activation à une vitesse signalée de zéro. La polarité de l'embrayage s'applique uniquement aux modes avec interrupteur physique. Une polarité incorrecte désactive ces modes. Sur les quatre variantes prises en charge, un défaut de vitesse du véhicule détecté désactive le mode "Launch". Un maintien à charge élevée lorsque le véhicule est immobile peut également entraîner ce défaut et relâcher la limite inférieure du régime moteur pour le mode "Launch". Une vitesse d'activation de zéro enregistrée dans une configuration plus ancienne doit être corrigée avant d'activer ou de mettre à jour une configuration activée.

### Mode de démarrage avec coupure de carburant

Le mode de carburant utilise la valeur la plus basse entre le paramètre de démarrage fixe et le seuil natif. Le mode automatique demande toujours une coupure douce + 96 RPM, avec une limite à ce seuil natif. Le RPM doux utilise indépendamment la valeur la plus basse entre le seuil doux natif et le seuil doux de démarrage. Le RPM dur peut être inférieur, égal ou supérieur au RPM doux ; le définir à une valeur inférieure ne modifie pas le RPM doux. Le chemin "dur" accélère la coupure progressive native au lieu de couper instantanément chaque cylindre. Le comportement par défaut peut commencer à rétablir le carburant alors que le RPM est toujours supérieur à un paramètre dur inférieur.

Deux réglages uniquement pour le carburant par défaut sont configurés sur **Suivre les valeurs d'origine** :

- **Hystérésis du carburant B :** la restauration progressive commence strictement en dessous du régime moteur nominal (soft RPM) moins cette valeur.
- **Hystérésis du carburant A :** efface les étapes de limitation restantes strictement inférieures au régime moteur nominal (soft RPM) moins cette valeur. La restauration progressive peut se terminer avant que ce seuil ne soit atteint.

Les deux réglages utilisent des paliers de 32 tours/minute, acceptent 0-8128 tours/minute et restent indépendants. La soustraction sature à zéro. **Lire les valeurs d'usine** lit la calibration d'usine correspondante actuelle. Au moins l'un des paramètres A ou B doit être inférieur au régime moteur de lancement. Si aucun des deux ne permet la récupération, V20 désactive le lancement et renvoie le contrôle au limiteur natif. Lorsque la calibration d'usine est active, soit le seuil de régime moteur d'usine est atteint, soit le lancement se désactive pendant une interruption active. L'hystérésis d'usine reste sélectionnée jusqu'à la fin de cette interruption. Les réglages d'allumage uniquement sont ignorés en mode carburant.

### Mode de coupure d'allumage et injection de carburant

En mode de démarrage du moteur, la vitesse de rotation nominale est ignorée. La coupure d'allumage commence à ou au-dessus de la vitesse de rotation nominale de démarrage et reprend strictement en dessous de la vitesse de rotation nominale de démarrage moins l'hystérésis de l'allumage, sauf si la vitesse ou la position de l'accélérateur permettent le démarrage en premier. Toutes les valeurs de vitesse de rotation utilisent des pas de 32 RPM. Le MS41.3 Contrôle de démarrage actuel utilise un stockage de calibration dédié et peut être configuré avec le contrôle du suralimentation. Suivez tout message de suppression pour une installation historique qui chevauche d'autres données de calibration.

Les modes d'allumage "Ignition Cut" et "Launch" ont des paramètres d'hystérésis du régime moteur et de largeur d'impulsion d'injecteur fixes distincts. La largeur fixe s'applique pendant que la demande de coupure d'allumage correspondante est active ; la sélection d'une plage de retard d'allumage ne l'active pas. **Conserver l'injection d'origine** utilise l'injection calculée par le calculateur. Une largeur **0 ms** personnalisée est une impulsion de base valide, mais ne garantit pas l'arrêt de l'injecteur. Les corrections natives du cylindre et de la batterie, la programmation et les coupures d'injection s'appliquent toujours. La version V21 reprend la largeur calculée par le calculateur lors de la reprise du démarrage, de l'injection groupée et de l'injection supplémentaire, ou lorsque l'impulsion corrigée est trop longue pour son cylindre. Le mode de démarrage de l'injection ignore ces paramètres d'allumage uniquement et utilise le limiteur de carburant progressif natif.

### Calage de l'allumage optionnel

Les modes d'allumage "Ignition Cut" (coupure d'allumage) et "Launch" (démarrage) ont chacun des paramètres de **plage de retard d'allumage** et d'**angle fixe de coupure d'allumage**. La plage définit une plage de régime moteur inférieure au seuil de coupure d'allumage correspondant ; elle est distincte de l'hystérésis du régime moteur et ne modifie pas l'injection. Sa valeur initiale est **192 RPM**. Un angle activé nécessite une plage positive inférieure au régime de coupure.

**Angle fixe de coupure d'allumage** par défaut : **Off**. Un angle personnalisé est absolu, de -23.625 à 0 degrés avant le point mort haut (PMH), par incréments de 0.375 degrés. Les valeurs négatives indiquent une position après le point mort haut. Zéro sélectionne le point mort haut ; ce n'est pas la même chose que Off.

Le mode de démarrage a son propre **angle d'allumage de coupure de carburant**, par défaut **Désactivé**, avec la même plage d'angles absolus et les mêmes pas que ceux décrits ci-dessus. Le dépassement commence lorsque le démarrage en mode carburant atteint son premier seuil, qu'il soit progressif ou brutal. Il se poursuit jusqu'à la restauration du carburant, et se termine lorsque tout le carburant est rétabli et que le régime moteur est inférieur à ce seuil. La désactivation du commutateur physique sélectionné, le dépassement des limites de vitesse/accélérateur ou l'intervention du limiteur intégré mettent fin à la demande de calage optionnelle du mode carburant. L'armement seul ne modifie pas le calage. Le mode de coupure d'allumage ignore ce paramètre du mode carburant ; le temps d'allumage et l'injection restent sous leur contrôle existant.

Pour l'avance à l'allumage optionnelle active, V21 utilise la valeur la plus élevée entre l'angle sélectionné et l'avance à l'allumage protégée native du calculateur : elle n'avance pas l'avance à l'allumage au-delà de cette protection. Les défauts liés à l'entrée native et aux capteurs de cliquetis conservent leur effet d'interdiction. Les corrections de cliquetis apprises sont conservées ; l'apprentissage affecté attend les coupures d'allumage réelles ou les modifications de l'avance à l'allumage, ainsi que la récupération des nouvelles données. Lorsque l'avance à l'allumage native répond déjà à l'angle demandé, ce réglage seul maintient actifs l'échantillonnage de l'oxygène et les corrections de carburant à court terme.

La télémétrie de l'angle demandé ne montre pas ce remplacement de planification final. Les vérifications logicielles ne remplacent pas la validation sur banc et sur véhicule.

### Composition sécurisée

1. Charger ou lire une image de base compatible.
2. Retirez tout module prédécesseur détecté lorsque cela est demandé.
3. Sélectionnez les correctifs et les dépendances requis, puis utilisez **Configurer** pour définir leurs paramètres.
4. Consultez les avertissements "Non testé" et les messages bloquants, et vérifiez les exigences d'écriture du démarrage dans **Détails**.
5. Construisez l'image et examinez le journal de construction.
6. Flashez le résultat archivé via le flux de travail normal de la mémoire Flash uniquement après l'avoir examiné.

<!-- pagebreak -->

## Configuration du calculateur et numéro de châssis (VIN) / EWS

### Configuration du calculateur

MS42/MS43 offre des calibrations spécifiques à la révision et des contrôles de programme pris en charge. Lisez le calculateur connecté ou ouvrez un fichier correspondant avant de modifier. Les modifications de programme utilisent l'outil d'écriture d'image complète partagé ; les modifications de calibration uniquement utilisent le chemin de calibration. Les options d'immobilisateur et de checksum apparaissent uniquement pour les révisions prises en charge. Lorsque vous copiez les paramètres d'une autre révision, examinez les éléments ignorés. Un module ne reçoit que les options qu'il prend en charge. Lors de la sauvegarde d'une MS43 calibration modifiée, l'application utilise le contexte de programme correspondant provenant de la source. Si celui-ci est manquant, sélectionnez une ROM complète de 512 KiB comme référence de checksum. Aucune fonction VANOS globale, désactivation complète du cliquetis, conversion IACV ou contrôle ASC complet n'est supposée à partir d'un paramètre de nom similaire. L'apprentissage de l'adaptation à l'octane ne désactive pas la détection ou la correction du cliquetis.

Dans la configuration du calculateur Windows, un fichier ouvert depuis le dossier "Bins" utilise **Enregistrer dans Bins…** et crée une copie nommée dans le dossier **Configuré**. Pour un fichier ouvert ailleurs, **Appliquer et enregistrer…** vous permet de choisir le nom et l'emplacement. Les deux affichent **Flasher…** et **Exporter BIN…** immédiatement après l'enregistrement. **Flasher sans enregistrer…** ouvre la même revue d'image temporaire que dans la section "Correctifs". Pour les modifications en direct du calculateur, **Écrire dans le calculateur** offre **Exporter BIN…** dans sa confirmation d'écriture. Sélectionnez **Enregistrer la copie modifiée dans Bins** si vous souhaitez une copie nommée de l'image modifiée dans le dossier **Configuré**.

Pour une modification en direct de MS42/MS43 sur Windows, la confirmation affiche la valeur de chaque paramètre modifié, telle que lue dans l'ECU, ainsi que la valeur que vous avez sélectionnée. Chaque paramètre est marqué **tune write** ou **full write** afin que vous puissiez voir l'étendue globale de la modification. L'application écrit uniquement la calibration (32 KiB sur MS42, 64 KiB sur MS43) ou le programme et la calibration à partir d'une image complète de 512 KiB. Les écritures de configuration en direct préservent le démarrage.

**Sauvegarder l’image d’origine du calculateur** enregistre l’image de 512 Kio avant tout effacement. Cette option est la même que dans l’onglet Programmation. L’enregistrement de la copie modifiée se règle indépendamment. Une lecture intégrale via la RAM peut servir de sauvegarde si elle provient de la même session et que le contenu du calculateur n’a pas changé. Pour une écriture via le protocole DS2 d’origine, une lecture intégrale de diagnostic convient également. Si seule la calibration a été lue pendant la préparation, ou si la lecture de diagnostic disponible ne convient pas à une écriture via la RAM, l’application effectue la sauvegarde intégrale requise.

Les détails suivants décrivent MS41 :

ECU Config expose les bits de configuration de calibration pris en charge, soit en mode fichier, soit en mode ECU connecté. Lisez d'abord les valeurs actuelles, modifiez uniquement les options comprises et écrivez via le chemin protégé normal. Certaines options affectent la vérification de la somme de contrôle ou les fonctionnalités essentielles du moteur ; leurs avertissements ne sont pas interchangeables avec la case à cocher facultative "Vérification de la relecture par l'hôte".

Pour une modification de calibration en direct de MS41 sur Windows, choisissez **Oui** à **Back Up First?** pour enregistrer l'image complète de l'ECU de 256 KiB dans des fichiers Bins. L'écriture ne modifie que le secteur de réglage de 24 KiB.

Les options de retour de sonde lambda sont déterminées par l'ID CAL exact car ID41, ID42, ID59 et ID85 ne partagent pas un octet 6 de codage. La désactivation ID12/ID60 O2 reste expérimentale et est disponible uniquement pour une cible ROM complète. Sélectionnez d'abord **O2 Programme de retour = Désactivé** ; la section de calibration affichera alors **Sondes lambda = Désactivées (Expérimental)**. La remise du programme à l'état activé supprime ce choix de calibration.

En mode ECU connectée, **Lire depuis le calculateur** active les fonctions de programmation prises en charge. Si la connexion actuelle dispose déjà d'une lecture complète archivée, l'application la réutilise. Sinon, un changement de programme permet à **Écrire dans le calculateur** de lire et d'archiver la ROM non modifiée de 256 Ko avant d'appliquer la configuration sélectionnée. Les modifications de calibration uniquement conservent le chemin d'écriture partielle plus rapide de 24 Ko. Les modifications de programme sont transmises au même module d'écriture de ROM complète sécurisé utilisé par l'onglet Flash, incluant la sélection automatique Soft-BSL/native-fast/standard-DS2 et la gestion des erreurs, la vérification des sommes de contrôle et des familles de flash, la politique de la zone de démarrage, la confirmation et la vérification de lecture optionnelle. Le flux de travail de configuration n'utilise jamais une image de base de variante différente comme conversion de firmware.

### Modification du numéro de châssis (VIN)

Pour MS42/MS43, **Read VIN / AIF** lit le numéro de châssis (VIN) actuel et l'historique de programmation. L'écriture du VIN utilise un emplacement d'historique libre si possible et gère les historiques complets ou interrompus via le flux d'écriture/de récupération partagé en RAM. Conservez les sauvegardes originales.

**Effacer les données ISN/appairage** efface les données ISN/appairage prises en charge. **Effacer également le VIN et l'historique de programmation** est facultatif. L'alignement EWS n'est pas effectué automatiquement. Le comportement modifié de l'appairage pour le modèle 43X001 n'est pas proposé lors de l'effacement initial.

Sur MS41, la modification du VIN avec Soft-BSL consiste à lire, modifier puis réécrire le secteur concerné. Elle nécessite un chargeur compatible installé, l’identification de la famille de mémoire flash, une connexion D2XX et une copie du secteur d’identité lue pendant la connexion en cours. L’application ne modifie que le champ codant le VIN et préserve le reste du secteur d’effacement.

### MS41 Alignement EWS2

L'alignement EWS est distinct de la modification du VIN. Il lit un code ISN DME en direct, applique le codage EWS2 validé, vérifie à nouveau la valeur immédiatement avant la transmission et nécessite l'accusé de réception EWS attendu.

### MS42/MS43 synchronisation EWS

MS42/MS43 fournit **Synchroniser EWS...** et **Réinitialiser la valeur de démarrage...** pour son flux de travail EWS3.3. Les deux utilisent le module DME et EWS connecté et nécessitent une confirmation explicite. Lisez le résultat renvoyé : une incompatibilité ou une valeur de démarrage indisponible indiquent une synchronisation infructueuse.

Ces opérations sont distinctes de la procédure de transfert ISN EWS2 de MS41, de l'édition du VIN et de la remise à zéro. La remise à zéro ne déclenche pas automatiquement l'une de ces actions ; l'appairage reste un choix distinct de l'utilisateur.

> [!WARNING]
> Ne présumez pas qu'une lecture du numéro de châssis (VIN) ou de l'identité mise en cache prouve l'état actuel du système EWS. Le numéro de châssis (VIN) et le système EWS utilisent des flux de travail distincts et des vérifications de propriété distinctes.

<!-- pagebreak -->

## Soft-BSL - MS41

![Contrôles d'installation et de récupération Soft-BSL](images/softbsl.png)

Soft-BSL installe un petit chargeur persistant dans la mémoire flash du calculateur. Le chargeur accepte un agent via DS2, le charge en RAM et transfère le contrôle à cet agent pour des lectures et des écritures à haute vitesse.

- Les lectures complètes et les lectures pour l'optimisation utilisent le même chemin optimisé de l'agent RAM.
- Les périphériques Intel et AMD/JEDEC utilisent leur agent et leur ensemble de commandes correspondants.
- Les écritures de programmes sur MS41.2 incluent le stockage de la somme de contrôle (checksum) requis par le programme CRC activé.
- Les écritures réussies finalisent le processus indépendamment de la vérification optionnelle de la relecture par l'hôte.

### Installation

L'installateur guidé identifie le calculateur, valide son image et sa famille de mémoire flash, crée une entrée temporaire, installe le chargeur persistant et confirme un fonctionnement normal DS2 après la séquence d'allumage requise. Il supprime ensuite l'entrée temporaire ; les opérations quotidiennes utilisent le chargeur persistant et les agents RAM actuels.

Si le délai d'attente de la vérification de préparation `E659=0xCC` expire, l'application libère l'adaptateur et vous demande de réaliser un cycle de contact, suivi de **Réessayer** ou **Annuler**. Aucune demande d'autorisation, d'effacement ou de programmation n'a été envoyée. Réessayer ouvre une nouvelle session native-rapide ; chaque délai d'attente répété nécessite une nouvelle décision.

### Écriture croisée des banques et démarrage

La prise en charge des banques doubles pour le 29F400BB est testée et fonctionne. L'outil peut écrire les deux moitiés et gérer les correctifs et les Soft-BSL de chaque banque.

Les nouvelles images AMD TOP intègrent une protection DS2 résidente. Avant l’effacement, elle refuse les écritures intégrales ou limitées au programme, tout en autorisant l’écriture normale de la calibration de 24 Ko. Les écritures intégrales et partielles via Soft-BSL restent accessibles selon la procédure habituelle. Les images BOTTOM conservent le comportement DS2 normal. La protection nécessite l’installation de l’image TOP préparée. La mise à jour de l’application seule ne modifie pas le calculateur. L’installation, la récupération à froid et le démarrage normal ont été testés au banc sur un MS41.0 équipé d’une AM29F400BB. La protection DS2 a été vérifiée hors ligne. Aucune écriture destructive en DS2 d’origine n’a été tentée sur matériel pour mettre cette protection à l’épreuve.

Pour les écritures avancées sur la mémoire flash ou le secteur de démarrage, suivez les instructions A17/secteur affichées et vérifiez la partie physique. Conservez les écritures normales de la configuration/du programme sur leur chemin habituel.

<!-- pagebreak -->

## Récupération BSL

![Contrôles de révision et de programmation du BSL matériel](images/bsl-unbricker.png)

Sélectionnez la famille de calculateurs avant de choisir une opération. L'onglet de bureau intégré contient des chemins MS41 et MS42/MS43 distincts. Le [logiciel de récupération matériel](https://github.com/CAATZ/MS41-BSL-Unbricker) reste MS41-specific..

La MS41 connexion communique via le chargeur de démarrage 80C166, même lorsque le contenu de la mémoire flash est vide ou corrompu. Les instructions de connexion ci-dessous s'appliquent à la MS41..

### MS41 connexion requise

- Connexion directe Tx/Rx duplex intégral ASC0.
- Format de trame série 8N1 sans suppression de l'écho K-Line.
- Impulsion de réinitialisation contrôlée par DTR lorsqu'elle est connectée au circuit de réinitialisation pris en charge.
- Corrigez les straps d'entrée de démarrage ALE/NMI.
- Corrigez la sélection de la puce et la moitié de la 29F400.

Les taux sélectionnables sont 9 600, 19 200 et 38 400 baud. Utilisez 38 400 comme taux D2XX préféré et sélectionnez 19 200 ou 9 600 lorsque l'adaptateur, le câblage ou la stabilité du signal nécessitent une solution de repli.

### MS41 Intel VPP

L'effacement/la programmation de la puce Intel 28F200 nécessite l'alimentation VPP/RP# 12 V correcte. Les composants AMD/JEDEC ne nécessitent pas cela. Le contrôle VPP reste désactivé jusqu'à ce que la famille de puces Intel soit sélectionnée.

### MS41 flux de lecture et d'écriture

1. Sélectionnez le port COM BSL dédié, la puce, la moitié physique, la région et le débit. L'application utilise la ligne de réinitialisation DTR pour le circuit pris en charge.
2. Pour une lecture, choisissez l'ordre de fichier complet de 256 Ko ou le réglage standard de 24 Ko.
3. Pour une écriture, sélectionnez directement l'image de référence ou préparez-en une à partir des **Fichiers BIN**, puis choisissez **Examiner le plan de flash**.
4. Vérifiez chaque plage d'adresses physiques et chaque prérequis dans l'aperçu.
5. Choisissez **Confirmer et programmer** uniquement lorsque le plan est correct.
6. Surveillez l'effacement, la programmation et la lecture complète de la région physique.
7. Retirez les liens VPP et les straps de démarrage avant de revenir au fonctionnement normal du bus K.

### Récupération matérielle MS42/MS43

Cette voie charge un agent RAM temporaire via le chargeur de démarrage matériel C167, sans dépendre du code de démarrage du calculateur fonctionnel ou d'une session DS2. Il s'agit d'un **candidat hors ligne en attente de qualification physique** ; les tests d'exécution native ne permettent pas de déterminer les timings électriques ni la récupération réussie d'un calculateur physique. Utilisez les instructions de démarrage matériel vérifiées pour le calculateur sélectionné ; le câblage MS41, la puce et les instructions Intel VPP mentionnés ci-dessus ne s'appliquent pas.

1. Déconnectez la session normale DS2. Sélectionnez **MS42** ou **MS43**, le port de l'adaptateur K-Line et le débit de données. La valeur par défaut est 125 000 bauds ; MS42 offre également 166 667 et MS43 offre 187,500. L'entrée de démarrage utilise 38 400/8N1.
2. Entrez manuellement le mode de démarrage matériel avant **chaque** vérification de connexion, lecture de l'ID de la puce, lecture ou écriture de la mémoire flash. L'application n'envoie pas de signal DTR ni ne réinitialise le calculateur.
3. Lisez la **mémoire flash complète** pour obtenir les octets bruts de 512 KiB, ou utilisez la fonction **calibrage** pour obtenir les données de calibrage de 32 KiB MS42 / 64 KiB MS43. Les lectures sont enregistrées dans des fichiers Bins ; une copie supplémentaire est optionnelle.
4. Pour une écriture, sélectionnez **tout** et une image complète correspondante de 512 Ko, ou **calibration** et une calibration compatible. La récupération du réglage nécessite des données de démarrage/programme en direct valides et un logiciel compatible. Choisissez **Review Flash Plan**, vérifiez son contenu, puis utilisez **Confirm and Flash** après une nouvelle entrée manuelle du démarrage.
5. Conservez le comportement par défaut, sauf si vous restaurez une sauvegarde exacte et fiable. La restauration complète préserve généralement l'identité active valide et la plage de mémoire flash conservée `0x4000..0x7FFF`. La restauration d'une sauvegarde exacte (qui remplace l'identité et les données conservées) remplace ces octets par les données de la référence complète et désactive la correction de la somme de contrôle. Elle ne restaure pas la mémoire EEPROM série MS43 distincte. L'absence d'identité active nécessite une sauvegarde exacte et fiable au lieu d'une image provenant d'un autre véhicule, avec une présomption de conservation de l'identité.
6. Avant toute effacement, l'application sauvegarde à la fois la mémoire flash brute originale et la mémoire flash cible préparée dans le dossier **backups/bsl/**. Elle vérifie le dispositif de mémoire flash et l'image, valide chaque secteur modifié et compare une lecture complète de 512 KiB avec la cible préparée. Ces sauvegardes et vérifications de lecture sont obligatoires.
7. Après le succès, relâchez le bootstrap, effectuez le cycle d'allumage comme indiqué et reconnectez-vous normalement. Il n'y a pas de réinitialisation automatique vers DS2.. Si la programmation échoue après l'effacement, conservez la cible préparée enregistrée, ré-entrez le mode de démarrage matériel et utilisez **Restaurer la sauvegarde exacte** avec cette cible pour la prochaine tentative de récupération.

<!-- pagebreak -->

## Dépannage

### Le port COM est indisponible

- Fermez les autres logiciels qui utilisent l'adaptateur.
- Actualisez la liste des ports.
- Confirmez si l'adaptateur K-Line normal ou l'adaptateur BSL séparé est requis.
- Reconnectez l'appareil FTDI et vérifiez son pilote Windows.

### D2XX n'est pas disponible

- Confirmez que le port COM sélectionné appartient à l'appareil FTDI prévu.
- Vérifiez que le pilote FTDI D2XX est installé.
- Normal DS2 peut utiliser la fonction de repli série standard à 9600.
- Le BSL matériel peut utiliser son fallback série compatible. Le mode DS2 rapide natif nécessite D2XX ; Soft-BSL peut revenir à son niveau série à faible vitesse pris en charge lorsque D2XX n'est pas disponible.

### La vérification de stabilité du chemin rapide échoue

Si un débit Soft-BSL échoue avant l’effacement, l’application peut réessayer à un débit Soft-BSL inférieur. Si un contrôle du mode DS2 rapide natif échoue avant l’effacement et que le retour du calculateur à son état normal est confirmé, l’application peut reprendre toute l’opération en DS2 normal. Avant de réessayer, vérifiez la latence de l’adaptateur, le câblage, la masse, la tension d’alimentation du calculateur et l’intégrité du signal.

### L'écriture a échoué

- Si l'interface utilisateur indique que l'effacement n'a pas commencé, corrigez le problème de connexion ou de fichier signalé et réessayez.
- Si l'interface utilisateur indique que la récupération est active, maintenez le contact sur ON et utilisez **Réessayer la récupération de la mémoire flash**.
- Si le système MS41 ne démarre plus et qu'aucune session conservée n'existe, préparez la connexion hardware-BSL.
- Pour MS42/MS43 dans cet état, le BSL-Unbricker intégré dispose d'une voie de récupération manuelle via le matériel. Il reste un candidat hors ligne en attente de qualification physique.
- Si une écriture hardware-BSL a échoué après l'effacement, utilisez la configuration cible sauvegardée et les instructions de récupération affichées ; ne supposez pas qu'une session normale DS2 existe.

### L'analyseur ROM ne peut pas charger les définitions

Utilisez **Définition de charge...** pour sélectionner une définition XML MS41 ou MS42/MS43 XDF correspondante. Ne copiez pas les définitions dans `_internal` ou tout autre répertoire d'exécution empaqueté. Si une définition enregistrée a été modifiée ou endommagée en dehors de l'application, supprimez-la et importez une copie valide. Confirmez la taille du fichier BIN et l'identité exacte du logiciel du calculateur avant de vous fier aux valeurs correspondantes.

### Les valeurs ou l'identité semblent incorrectes

Arrêtez l'opération. Confirmez le calculateur connecté, le fichier, la variante, l'ordre des octets et la définition. Relisez la valeur via un chemin indépendant avant d'écrire quoi que ce soit.

### Exporter un ensemble de support

Choisissez l'étiquette de version en bas à droite de la fenêtre principale, puis **"Exporter le package de support"**. Le fichier ZIP contient des informations sur la version, ainsi que, le cas échéant, des métadonnées spécifiques à la confidentialité et une valeur SHA-256 pour le fichier BIN sélectionné, le dernier fichier CSV de données en direct et le dernier journal natif rapide. Il inclut également les journaux d'écriture disponibles MS42/MS43 pour les opérations de flash, de stockage, d'identité et de BSL matérielle. Ceux-ci conservent les champs de diagnostic tels que la phase, la commande, le statut et le résultat. L'exportateur exclut les ROM brutes, les sauvegardes de stockage et les charges utiles de programmation.

Un journal de session est facultatif car il peut contenir le VIN, le numéro de série d'identification (ISN), les identifiants du calculateur, les chemins d'accès locaux et les erreurs détaillées. L'application vous demande avant d'inclure ce journal. Les noms de fichiers binaires, le VIN, l'ISN, les notes et les identifiants du calculateur sont exclus des métadonnées par défaut, et des noms de membres ZIP génériques sont utilisés.

<!-- pagebreak -->

## Listes de contrôle finales

### Avant une lecture normale

- [ ] La tension du calculateur est stable.
- [ ] La sélection de la ligne K normale/connexion directe correspond au câblage.
- [ ] Le port COM correct est sélectionné.
- [ ] La ROM complète ou la calibration est sélectionnée intentionnellement pour la famille de calculateurs connectée.
- [ ] L'emplacement de sortie n'écrasera pas un fichier irremplaçable.

### Avant une écriture normale

- [ ] La taille du fichier cible et la variante du calculateur correspondent à la tâche prévue.
- [ ] La famille de puces flash détectée est compatible avec l'image et le chemin.
- [ ] La correction de la somme de contrôle est activée, sauf s'il existe une raison documentée pour le contraire.
- [ ] Les options "Sauvegarder" et "Vérifier" reflètent la décision de l'opérateur.
- [ ] L'alimentation stable et la récupération matérielle sont disponibles.
- [ ] Aucun autre logiciel n'utilise le port COM.

### Avant la programmation BSL du matériel MS41

- [ ] Le câblage direct ASC0 et les straps de démarrage sont corrects.
- [ ] La famille de puces et la moitié de la 29F400 sont correctes.
- [ ] Intel VPP est actif uniquement pendant la phase d'écriture Intel.
- [ ] Le plan d'adresses physiques examiné correspond à la région prévue.
- [ ] L'image de référence a la taille et l'ordre des octets corrects.
- [ ] Un plan de récupération existe en cas d'interruption de la programmation.

### Avant la récupération du firmware (BSL) matérielle MS42/MS43

- [ ] La famille sélectionnée et la procédure de démarrage physique vérifiée correspondent au calculateur.
- [ ] La ligne K normale DS2 est désactivée et une nouvelle entrée de démarrage manuel est prête.
- [ ] L'image complète ou la calibration correspondante est sélectionnée ; le choix de la restauration exacte est intentionnel.
- [ ] L'emplacement de sauvegarde peut conserver les images originales et préparées de 512 KiB.
- [ ] La qualification hors ligne et le cycle d'allumage manuel post-écriture de la séquence sont compris.

<!-- pagebreak -->

## Clause de non-responsabilité

BimmerStein ECU Tool est un logiciel expérimental destiné uniquement à une utilisation hors route, en compétition, pour la recherche et sur banc d'essai. Il est fourni "tel quel", sans aucune garantie, dans la mesure maximale autorisée par la loi applicable.

La programmation de l'ECU, les modifications de calibration, les correctifs de firmware et les opérations de récupération peuvent entraîner une perte de données, un ECU qui ne démarre pas, des dommages au moteur ou au véhicule, un comportement inattendu du moteur ou des conditions de fonctionnement dangereuses. L'utilisateur assume tous les risques liés à la connexion, à la configuration, à la modification ou à la mise à jour d'un ECU et est responsable de la conservation de sauvegardes appropriées, d'une alimentation stable et d'une méthode de récupération appropriée.

L'utilisateur est seul responsable de déterminer si toute opération ou modification est légale et conforme aux réglementations applicables en matière d'émissions, de sécurité, d'immatriculation, de compétition et autres. Une désignation "tout-terrain" ne signifie pas qu'une modification particulière est légale.

BimmerStein ECU Tool est un logiciel indépendant et n'est affilié ni approuvé par BMW AG ou les fabricants d'interfaces. Rien dans ce disclaimer ne limite les droits accordés en vertu de la GNU General Public License version 3.

## Projet et licence

BimmerStein ECU Tool est un logiciel indépendant pour les workflows compatibles BMW MS41/MS42/MS43. Il n'est affilié ni approuvé par BMW AG ou les fabricants d'interfaces.

Le logiciel est destiné uniquement à une utilisation hors route, en compétition, pour la recherche et en laboratoire. Il n'est pas conçu ni certifié pour modifier un véhicule utilisé sur des voies publiques.

Copyright (C) 2026 CAATZ. Cette version publique est distribuée sous la GNU General Public License version 3 (`GPL-3.0-only`). Les dépendances regroupées conservent leurs propres conditions ; les fichiers de définition importés par l'utilisateur conservent les conditions de leurs sources. Consultez `LICENSE.txt` et `THIRD_PARTY_NOTICES.md` dans le paquet de distribution.
