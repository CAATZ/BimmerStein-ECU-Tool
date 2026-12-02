# BimmerStein ECU Tool — Bêta 21

Version 0.1.0b21

## Changements depuis la bêta 20

- **Choix de la langue.** Dans les paramètres, choisissez **English**, **Spanish** ou **French**. Ce réglage s’applique aux menus, aux procédures, aux boîtes de dialogue et aux descriptions intégrées des codes défaut. Les manuels sont également fournis dans les trois langues. Si vous changez de langue pendant une opération, le réglage prend effet à la fin de celle-ci.
- **Édition de fichiers BIN et XDF.** L’éditeur respecte le nombre de décimales défini dans le fichier XDF et accepte la virgule décimale en français. Les noms, descriptions, identifiants et formules de la définition importée sont conservés. Une même modification produit un fichier BIN identique dans les trois langues. Sur MS41, l’aperçu du régime moteur s’actualise aussi lorsque vous utilisez les flèches du champ de saisie.
- **Bibliothèque de fichiers BIN et diagnostic.** Le dossier sélectionné est conservé lors d’un changement de langue. Les noms de fichiers et les notes gardent leur libellé d’origine. Les graphiques de diagnostic, les commandes de données en temps réel et les messages de récupération suivent la langue choisie. Si une lecture aboutit mais que l’archivage échoue, vous pouvez choisir un autre emplacement.
- **Configuration des MS42 et MS43.** Sur les versions prises en charge, l’application peut lire la configuration du calculateur connecté, comparer les modifications demandées à une nouvelle lecture et déterminer les régions à programmer. Sur MS43, l’application relance une seule fois l’identification initiale de l’agent résident après réception d’une réponse B4 valide.
- **Reconnexion après la programmation.** Après avoir programmé un MS42 ou un MS43 avec succès, vous pouvez vous déconnecter, puis vous reconnecter au même calculateur ou à un autre sans avoir à confirmer le cycle de contact dans l’application.
- **Vérification de l’écriture complète sur MS41.** Si vous activez la vérification après une écriture complète via la liaison standard à 9 600 bauds, l’application contrôle la totalité du secteur de calibration de 64 Kio, y compris les 40 derniers Kio que les versions précédentes omettaient.
- **Configuration du calculateur.** À l’ouverture d’un fichier BIN, les commandes de gestion des fichiers et les instructions conservent la langue sélectionnée. À la largeur de fenêtre par défaut, les noms de fichiers longs et les réglages de boîte de vitesses s’affichent en entier. En français, les options réservées aux boîtes manuelles et celles réservées aux boîtes automatiques ont désormais des libellés distincts.
- **Limiteurs MS41.** Ignition Cut V23 corrige le défaut du capteur de position du vilebrequin (code BMW 83) qui pouvait apparaître au déclenchement du limiteur. Il conserve également le compteur d’échantillons servant au calcul de la tension moyenne de la batterie lors du redémarrage du convertisseur analogique-numérique. Sur une image sans correctif, l’installation de Launch Control V20 sélectionne la révision correspondante d’Ignition Cut. La mise à niveau d’une installation existante exige que sa révision soit reconnue.

## Avant utilisation

**Le codage et la conversion guidée de la transmission sont HAUTEMENT EXPÉRIMENTAUX. Leur utilisation est déconseillée car les essais sont encore incomplets.** Si vous choisissez d’utiliser l’une de ces fonctions, conservez le codage d’origine et une sauvegarde complète. Prévoyez des modules de rechange ou un moyen de récupérer les modules que vous comptez coder.

**Ignition Cut et Launch Control sont HAUTEMENT EXPÉRIMENTAUX.** La validation sur véhicule reste incomplète. Ne comptez pas sur ces fonctions pour protéger le moteur. N’utilisez pas la coupure d’allumage sur un véhicule équipé d’un catalyseur. Le carburant imbrûlé peut endommager l’échappement. Vérifiez l’état de validation du correctif pour la version exacte du micrologiciel.

Maintenez une alimentation stable pendant toute intervention sur le calculateur. Si la programmation est interrompue, suivez les instructions de récupération affichées par l’application.

## Téléchargements pour Windows

Des programmes d’installation et des archives ZIP portables sont proposés pour Windows 10/11 et Windows 7 SP1, en x64 et en x86. Choisissez le paquet correspondant à votre système et à son architecture. Extrayez toute l’archive ZIP avant de démarrer l’application. Vérifiez la somme de contrôle à l’aide de `SHA256SUMS.txt`. La validation sur Windows 7 SP1 reste à effectuer.

Les paquets comprennent les manuels. Le fichier `BimmerStein MS41 Patch Definitions.xml` se trouve dans le même dossier que l’exécutable. Les listes XDF compatibles de la communauté sont disponibles séparément.

**USAGE RÉSERVÉ AU HORS-ROUTE, À LA COMPÉTITION, À LA RECHERCHE ET AUX ESSAIS SUR BANC.**

Copyright (C) 2026 CAATZ. Licence GNU GPL version 3 (GPL-3.0-only).
