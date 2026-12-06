# BimmerStein ECU Tool — Bêta 22

Version 0.1.0b22

## Changements depuis la bêta 21

- **Écriture du programme MS41.1.** Sur le firmware 1437806, les versions précédentes pouvaient omettre une partie de la coupure d’allumage V23 ou du Launch Control malgré une somme de contrôle correcte. La bêta 22 écrit la zone étendue du programme. Si vous avez utilisé une version précédente pour écrire l’un de ces correctifs, vérifiez le BIN et refaites une écriture complète avec vérification.
- **Launch Control V21 pour MS41.1.** Notez vos réglages, retirez l’ancien correctif, installez la V21 et vérifiez les réglages avant l’écriture. Sur MS41.1, seules la détection et la suppression de la V20 restent possibles. MS41.0, MS41.2 et MS41.3 conservent la V20. La coupure d’allumage reste en V23.
- **Vérification des écritures MS41.** La relecture facultative compare désormais les deux zones complètes du programme, y compris les octets qui doivent rester effacés. Si l’écriture choisie ne peut pas reproduire l’image, l’application s’arrête avant l’effacement.
- **Lectures rapides successives.** Une première lecture juste après la mise du contact pouvait entraîner un dépassement du délai à la lecture suivante. L’application attend désormais que le calculateur soit prêt avant de changer de vitesse. S’il est déjà prêt, la lecture commence immédiatement.
- **Mises à jour Windows.** Installez la bêta 22 manuellement. Pour les prochaines versions, ouvrez **Paramètres → Mises à jour du logiciel**. La recherche quotidienne et le téléchargement automatique sont facultatifs. L’application vérifie la signature de la liste des mises à jour et contrôle le téléchargement. Vous choisissez quand lancer l’installation. Pour la version portable, extrayez le ZIP dans un nouveau dossier.

## Avant utilisation

**Le codage et la conversion guidée de la transmission sont HAUTEMENT EXPÉRIMENTAUX. Leur utilisation est déconseillée car les essais sont encore incomplets.** Si vous choisissez d’utiliser l’une de ces fonctions, conservez le codage d’origine et une sauvegarde complète. Prévoyez des modules de rechange ou un moyen de récupérer les modules que vous comptez coder.

**Ignition Cut et Launch Control sont HAUTEMENT EXPÉRIMENTAUX.** La validation sur véhicule reste incomplète. Ne comptez pas sur ces fonctions pour protéger le moteur. N’utilisez pas la coupure d’allumage sur un véhicule équipé d’un catalyseur. Le carburant imbrûlé peut endommager l’échappement. Vérifiez l’état de validation du correctif pour la version exacte du micrologiciel.

Maintenez une alimentation stable pendant toute intervention sur le calculateur. Si la programmation est interrompue, suivez les instructions de récupération affichées par l’application.

## Téléchargements pour Windows

Des programmes d’installation et des archives ZIP portables sont proposés pour Windows 10/11 et Windows 7 SP1, en x64 et en x86. Choisissez le paquet correspondant à votre système et à son architecture. Extrayez toute l’archive ZIP avant de démarrer l’application. Vérifiez la somme de contrôle à l’aide de `SHA256SUMS.txt`. La validation sur Windows 7 SP1 reste à effectuer.

Les paquets comprennent les manuels. Le fichier `BimmerStein MS41 Patch Definitions.xml` se trouve dans le même dossier que l’exécutable. Les listes XDF compatibles de la communauté sont disponibles séparément.

**USAGE RÉSERVÉ AU HORS-ROUTE, À LA COMPÉTITION, À LA RECHERCHE ET AUX ESSAIS SUR BANC.**

Copyright (C) 2026 CAATZ. Licence GNU GPL version 3 (GPL-3.0-only).
