# BimmerStein ECU Tool — Bêta 23

Version 0.1.0b23

## Nouveautés depuis la bêta 22

Sur MS41, vous pouvez régler la progressivité de la coupure à l’approche du régime limite, configurer le Launch Control séparément et sélectionner les paramètres des deux limiteurs en un clic pour les enregistrer. Sur les 29F400 à deux banques, vous pouvez aussi restaurer la banque de travail depuis Golden TOP.

> **Ignition Cut et Launch Control sont HAUTEMENT EXPÉRIMENTAUX.** Les essais sur véhicule sont incomplets. Ne comptez pas sur ces fonctions pour protéger le moteur. N’utilisez pas la coupure d’allumage sur un véhicule équipé d’un catalyseur. Le carburant imbrûlé peut endommager l’échappement.
>
> **Le codage et la conversion guidée de la transmission sont HAUTEMENT EXPÉRIMENTAUX. Nous déconseillons ces deux fonctions.** Les essais sont incomplets. Si vous décidez de les utiliser, conservez le codage d’origine et une sauvegarde complète. Prévoyez des modules de rechange ou un moyen de récupérer ceux que vous comptez coder.

## MS41 · Ignition Cut V33 et Launch Control V30

- **Coupure progressive de l’allumage.** Choisissez à quel régime commencer à supprimer des étincelles et dans quelle proportion. Avec une limite à 6 816 tr/min et une plage de 192 tr/min, la coupure partielle commence à 6 624 tr/min. Réglez la plage à zéro pour une coupure franche uniquement.
- **Injection.** Chaque limiteur utilise désormais une correction de −80 % à +80 % à la place d’un temps d’injection fixe. Elle s’applique uniquement pendant la coupure totale de l’allumage. Vérifiez le taux d’utilisation des injecteurs avant d’enrichir.
- **Avance à l’allumage.** Retirez un nombre de degrés à l’avance calculée par le calculateur ou fixez une avance maximale. En mode allumage, appliquez la correction d’un coup ou progressivement avec le régime.
- **Commande du Launch.** Au relâchement du contacteur, le Launch peut se désactiver ou rester armé pendant le départ (réglage par défaut).
- **Température du liquide de refroidissement.** Chaque limiteur d’allumage a son propre seuil. Si le Launch se désarme à ce seuil, **le moteur peut dépasser le régime de départ réglé**. Le Launch par coupure d’injection ignore ce réglage.
- **Données en temps réel.** Le nouveau préréglage **Limiteur** regroupe le régime, l’état du Launch, les demandes de coupure, les corrections d’injection, la source de la consigne d’avance et la protection thermique. Les paramètres disponibles dépendent des correctifs installés.

**Vous reprenez une cartographie de la bêta 22 ?** Sauvegardez d’abord le BIN complet et vos réglages. Quand vous sélectionnez le Launch, l’application sélectionne aussi le correctif Ignition Cut requis. Les anciens temps d’injection fixes passent à 0 % de correction. Le calculateur reprend donc son calcul habituel. Si l’ancienne version ne proposait pas la coupure progressive ou les seuils de température, ces options restent désactivées par défaut. Réglez la coupure progressive dans l’application pour qu’elle recalcule la courbe. Contrôlez les deux limiteurs avant de lancer une écriture complète avec vérification.

## MS41 · Programmation et récupération

- **Restaurer la banque BOTTOM** est une nouvelle option pour les 29F400 équipées d’un sélecteur. Démarrez sur Golden TOP pour restaurer la banque de travail effacée depuis TOP ou depuis un BIN complet compatible. Par défaut, l’application conserve l’identité du calculateur inscrite dans le fichier. Vous pouvez choisir celle de Golden TOP.
- **Écrire la sauvegarde TOP** se lance depuis la banque de travail BOTTOM. L’application contrôle la position du sélecteur, vérifie l’écriture et confirme le retour sur BOTTOM.
- **BSL-Unbricker** enregistre la puce, la banque et la zone dans les sauvegardes partielles. Le calcul de la somme de contrôle tient désormais compte des octets du programme qui restent dans le calculateur.

Maintenez une alimentation stable et ne changez de banque que sur demande. **Terminer la récupération** annule la nouvelle tentative et libère l’adaptateur. Les sauvegardes et journaux restent disponibles, mais l’écriture peut être incomplète.

## MS41 · Défauts et adaptations

- **Mémoire secondaire.** L’application affiche le nombre de défauts dans chaque mémoire. Si la vue **Mémorisé** est vide et que la mémoire **Secondaire** contient des défauts, celle-ci s’ouvre automatiquement. La mémoire secondaire peut contenir des défauts que le calculateur n’a pas encore confirmés. Leur compteur de validation est désormais visible. Quand vous effacez les défauts moteur, l’application efface les deux mémoires puis les relit.
- **Défauts d’allumage.** Le code BMW 210 concerne la mesure du courant d’allumage sur plus de deux cylindres. Le code BMW 56 indique un circuit ouvert au niveau de la résistance de retour du courant d’allumage.
- **Corrections de richesse.** Après une remise à zéro des corrections de richesse ou de toutes les adaptations, l’application relit les valeurs et vous avertit si elles restent non nulles. Si la lecture échoue, l’ancienne valeur disparaît de l’écran. Après tout effacement de défauts ou d’adaptations, coupez le contact et attendez l’arrêt complet du calculateur. Remettez le contact et relisez les valeurs avant de démarrer le moteur ou de programmer.
- **Door Magic V4 est expérimental sur MS41.2 et MS41.3.** Avant le redémarrage, l’entrée normale en Soft-BSL (0x2A) enregistre et vérifie dans l’EEPROM les effacements de défauts et les remises à zéro des corrections de richesse en attente. L’accès direct au chargeur saute cette étape. Les autres adaptations exigent toujours un arrêt complet du calculateur. Les essais sur banc et sur véhicule restent à effectuer.

La mise à jour de l’application Windows seule ne modifie pas le calculateur. Pour passer d’une installation V2 ou V3 complète à la V4, faites une sauvegarde complète, vérifiez-la et utilisez l’assistant d’installation de Soft-BSL. Si l’installation est partielle ou mêle plusieurs versions, utilisez un BIN complet dont vous avez vérifié l’intégrité.

## Autres corrections

- **MS41.** La **Configuration du calculateur** écrit uniquement les champs que vous modifiez. L’application vous avertit si la conservation du secteur de démarrage empêche le retrait d’un correctif. Si la somme de contrôle est incorrecte, vous recevez un avertissement et conservez la lecture d’origine.
- **MS42/MS43.** Les sauvegardes de mémoire se rouvrent avec la version logicielle enregistrée. Même si des données de démarrage manquent dans une lecture de diagnostic, vous pouvez toujours écrire le programme et la calibration. Pour remplacer le code de démarrage, utilisez une lecture brute par agent RAM ou BSL matériel.
- **Windows.** Les éditeurs de correctifs et de listes XDF conservent les modifications en attente pendant la validation. Les écrans de diagnostic, de données en temps réel, d’EEPROM et de récupération s’adaptent mieux aux petites fenêtres.

## Mise à jour de l’application Windows

Sauvegardez d’abord vos fichiers. Dans la bêta 22, ouvrez **Paramètres → Mises à jour du logiciel**. Pour une mise à jour manuelle, choisissez le paquet x64 ou x86 adapté à Windows 10/11 ou à Windows 7 SP1. Vérifiez le fichier téléchargé à l’aide de `SHA256SUMS.txt`, puis lancez le programme d’installation ou extrayez toute l’archive ZIP portable dans un nouveau dossier. La validation sur Windows 7 SP1 reste à effectuer.

Les paquets comprennent les manuels. Le fichier `BimmerStein MS41 Patch Definitions.xml` se trouve dans le même dossier que l’exécutable. Les listes XDF compatibles de la communauté sont disponibles séparément.

**USAGE RÉSERVÉ AU HORS-ROUTE, À LA COMPÉTITION, À LA RECHERCHE ET AUX ESSAIS SUR BANC.**

Copyright (C) 2026 CAATZ. Licence GNU GPL version 3 (GPL-3.0-only).
