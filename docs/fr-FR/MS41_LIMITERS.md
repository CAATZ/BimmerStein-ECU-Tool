# Guide rapide MS41 · Ignition Cut V33 et Launch Control V30

**Windows Beta 23 · MS41.0, MS41.1, MS41.2 et MS41.3 SS1v2**

> **FONCTIONS HAUTEMENT EXPÉRIMENTALES.** Les essais sur véhicule sont incomplets. Conservez les protections d’origine du calculateur. **N’utilisez pas la coupure d’allumage sur un véhicule équipé d’un catalyseur.** L’injection peut continuer pendant la coupure d’allumage. Le carburant imbrûlé peut endommager l’échappement. Les exemples ci-dessous illustrent le fonctionnement des réglages. Ils ne constituent pas des recommandations pour votre moteur.

## Choisir le limiteur à utiliser

| Objectif | Dans Correctifs |
| --- | --- |
| Limiteur de régime principal seul | Sélectionnez **Coupure d'allumage**. Choisissez **Toujours actif (limiteur de régime moteur)** ou une entrée d’interrupteur dont vous avez vérifié le signal. Laissez le Launch désactivé. |
| Launch seul | Sélectionnez **Launch Control**. L’application sélectionne aussi **Coupure d'allumage**. Pour le limiteur principal, laissez **Entrée de l'interrupteur** sur **Désactivé**. Choisissez le mode et le type de coupure du Launch. |
| Les deux | Configurez chaque correctif séparément. Vérifiez les deux consignes de régime et les entrées affectées à chaque limiteur. Un même interrupteur peut activer les deux. |

1. Conservez une sauvegarde complète vérifiée et une copie de vos réglages actuels. Dans **Correctifs**, utilisez **Charger le fichier BIN de base…** ou **Lire l’image de base du calculateur** avec une image complète compatible de 256 Kio. Vérifiez le firmware et sa révision dans **Détails**.
2. Sélectionnez les correctifs et cliquez sur **Configurer** pour chacun. **Examiner les modifications** affiche les valeurs arrondies. Confirmez les réglages, puis utilisez **Enregistrer dans les fichiers Bins…** pour créer une image distincte. Un astérisque à côté de **Configurer** signale des modifications en attente.
3. Vérifiez le journal de création et le fichier BIN enregistré. L’installation ou la mise à jour de ces correctifs exige une écriture complète avec vérification. Sur MS41.1, l’outil d’écriture doit aussi couvrir l’extension de la zone basse de la mémoire programme. Une somme de contrôle valide ne suffit pas à confirmer l’écriture du correctif.

**Vous faites une mise à jour ?** Le Launch et le correctif de coupure d’allumage qu’il utilise se mettent à jour ensemble. Les anciens temps d’injection fixes sont remplacés par une **correction de 0 %**. La coupure progressive et les limites de température du liquide de refroidissement sont désactivées par défaut si l’ancienne révision ne les proposait pas. Vérifiez les deux limiteurs avant l’écriture. Pour retirer les deux correctifs, commencez par le Launch.

## Régler la coupure d’allumage

Ces réglages s’appliquent au limiteur principal et au Launch en mode **Type de coupe → Allumage (coupure partagée)**. Chacun a ses propres valeurs. Le régime se règle par pas de 32 tr/min.

| Commande | Effet |
| --- | --- |
| **Entrée de l'interrupteur** | Pour le limiteur principal, choisissez **Désactivé**, **Toujours actif (limiteur de régime moteur)** ou un interrupteur sur la broche 80, 81 ou 82. Vérifiez le signal réel avant d’utiliser une broche. Pour désactiver le limiteur, choisissez **Désactivé**. Un régime de zéro reste un seuil de coupure. |
| **Limite du régime moteur** / **Seuil de coupure** | La coupure totale d’allumage commence à ce régime. Sur le Launch, le champ s’appelle **Seuil de coupure** même en mode allumage. **Limitation brutale du régime moteur** est sans effet dans ce mode. |
| **Plage de coupure progressive** | Écart sous la limite à partir duquel commence la coupure partielle. Plus la plage est large, plus la coupure commence tôt. Choisissez de 32 à 512 tr/min, avec une valeur inférieure à la limite. À zéro, la coupure est directement totale. |
| **Coupure progressive maximale** | Proportion maximale d’étincelles supprimées au dernier pas avant la coupure totale. Choisissez entre 1/17 et 16/17 des allumages concernés. La valeur par défaut est de 6/17 (35,3 %). Une valeur plus élevée supprime davantage d’étincelles. La coupure totale commence toujours à la limite. |
| **Hystérésis du régime moteur** / **Hystérésis du régime moteur de l'allumage** | La coupure totale cesse quand le régime passe strictement sous la limite diminuée de cet écart. Plus l’écart est grand, plus la coupure totale dure. Un écart nul ou supérieur ou égal à la limite donne une hystérésis nulle. La coupure partielle peut encore intervenir à la descente du régime. |
| **Spark-cut fuel correction** | Augmente ou réduit de 80 % au maximum la quantité de carburant calculée pour chaque banc, avant prise en compte du délai d’ouverture des injecteurs. À zéro, l’injection reste inchangée. La correction intervient uniquement en coupure totale d’allumage. Le correctif ne plafonne pas le temps d’injection. Vérifiez la capacité et le taux d’utilisation des injecteurs avant d’enrichir. |
| **Température maximale du liquide de refroidissement** | Désactivée par défaut ou réglable de 0 à 135 °C par pas de 0,75 °C. Dès que le seuil est atteint ou qu’un défaut de température du liquide est détecté, ce limiteur cesse de demander la coupure d’allumage, la modification de l’avance et la correction de carburant. Le Launch par coupure d’injection ignore ce réglage. |

**Exemple.** Avec une limite à 6 816 tr/min, une plage de 192 tr/min et un maximum de 6/17, la coupure partielle commence à 6 624 tr/min avec 1/17 des étincelles supprimées. Elle atteint 6/17 à 6 784 tr/min, puis devient totale à 6 816 tr/min. Avec une hystérésis de 96 tr/min, la coupure totale cesse **sous 6 720 tr/min**. Par pas de 32 tr/min, le premier régime possible est donc de 6 688 tr/min.

Modifiez la courbe de coupure progressive dans l’application. Si elle signale un écart, ouvrez **Examiner les modifications** sans rien modifier d’autre et confirmez la réparation. Le fichier XML fourni ne contient pas la courbe. Si les deux limiteurs d’allumage peuvent intervenir, la consigne la plus basse détermine la rampe. À régime égal, le limiteur principal est prioritaire. En coupure totale, la correction de carburant du Launch est prioritaire. Lorsque le Launch par coupure d’injection est actif, les deux corrections sont suspendues.

## Régler le Launch

| Commande | Effet |
| --- | --- |
| **Interrupteur / mode** | **Désactivé** coupe le Launch. Avec **Toujours (sans interrupteur)**, la vitesse et l’ouverture du papillon restent prises en compte. Sinon, choisissez la broche câblée, 80, 81 ou 82. |
| **Polarité d'embrayage** | Avec une entrée physique, choisissez **Niveau actif** si la tension mesurée pédale enfoncée est de 5 V ou **Niveau bas actif** si elle est de 0 V. Vérifiez les deux positions de la pédale. |
| **Désactivation du Launch** | **Maintenir au départ** (par défaut) garde le Launch armé après le relâchement de l’interrupteur. **Désactiver au relâchement** le désarme dès la lecture suivante de l’entrée. Dans les deux modes, le relâchement peut mettre fin à la correction d’avance optionnelle du Launch. La reprise de l’injection peut se poursuivre. |
| **Vitesse d’armement** | Le Launch peut s’armer ou se réarmer uniquement **en dessous** de cette vitesse. Réglez-la sur 1 km/h pour exiger une vitesse mesurée de 0 km/h. |
| **Vitesse maximale** | Elle doit dépasser la vitesse d’armement. Le Launch se désarme **dès que cette vitesse est atteinte ou dépassée**. Entre les deux seuils, il peut rester armé mais ne peut pas se réarmer. |
| **Papillon des gaz minimum** | L’ouverture du papillon doit atteindre cette valeur pour armer le Launch. Si elle redescend sous ce seuil, il se désarme. Comparez ce réglage au pourcentage d’ouverture réellement indiqué par le calculateur. |
| **Type de coupe** | **Allumage (coupure partagée)** utilise les réglages d’allumage ci-dessus. **Injection (limiteur d’origine)** utilise la coupure par paliers des injecteurs gérée par le calculateur et les réglages ci-dessous. |

**Si le Launch se désarme, le régime peut dépasser sa consigne.** Un défaut du signal de vitesse peut désarmer le Launch, même à l’arrêt. La protection thermique désarme le Launch par coupure d’allumage même avec **Maintenir au départ**. Le limiteur principal indépendant ou le limiteur habituel du calculateur peut encore intervenir. Après déclenchement de la protection thermique, la température du liquide doit redescendre d’au moins 3 °C sous le seuil et le régime doit repasser sous toutes les plages actives. Au démarrage et après un défaut de capteur, deux mesures valides sont nécessaires. Les conditions d’armement du Launch doivent à nouveau être réunies.

### Launch par coupure d’injection uniquement

- **Seuil de coupure** déclenche la coupure d’injection par paliers. Le seuil le plus bas entre celui du Launch et celui de la coupure progressive du calculateur s’applique.
- **Limitation brutale du régime moteur** accélère la coupure par paliers. **Automatique** demande le seuil de coupure majoré de 96 tr/min. Le seuil de coupure brutale du calculateur plafonne cette valeur indépendamment. Abaisser ce réglage ne déplace pas le seuil de coupure progressive et ne coupe pas instantanément tous les cylindres.
- **Hystérésis du débit de carburant B** amorce la reprise progressive de l’injection sous le seuil de coupure progressive effectif diminué de B. **Hystérésis du débit de carburant A** annule les paliers restants sous ce même seuil diminué de A. **Suivre les paramètres d'origine** reprend la valeur correspondante de votre cartographie. A est prioritaire. Pour obtenir une phase distincte de reprise progressive, choisissez B inférieur à A. Gardez au moins un des deux écarts inférieur au seuil de coupure progressive effectif.

**Exemple.** Avec un seuil de coupure progressive effectif de 4 000 tr/min et B réglé à 64, la reprise progressive commence sous 3 936 tr/min. Avec A réglé à 160, les paliers restants sont annulés sous 3 840 tr/min. Le limiteur habituel du calculateur peut prendre le relais pendant la reprise.

## Régler l’avance séparément

| Commande | Effet |
| --- | --- |
| **Spark-cut timing** / **Fuel-cut timing** | **Désactivé** laisse l’avance inchangée. **Relative** soustrait un retard à l’avance calculée par le calculateur après application des protections. **Absolute** plafonne l’avance. En coupure d’injection, la correction d’avance s’applique immédiatement au premier seuil de coupure atteint, progressif ou brutal, si les conditions sont réunies. L’armement seul ne modifie pas l’avance. |
| **Relative retard** | Retard à soustraire, de 0,375° à 24°. Avec 18° d’avance, un retard de 6° donne une consigne de 12°. |
| **Absolute cap** | De −23,625° à +24° avant le point mort haut. Une valeur négative correspond à un allumage après le point mort haut. Un plafond de 12° ramène une avance de 18° à 12° et laisse une avance de 9° inchangée. |
| **Timing range** | Écart sous le régime de coupure totale d’allumage à partir duquel la correction d’avance commence. Choisissez au moins 32 tr/min et une valeur inférieure au régime de coupure. Cette plage est indépendante de la coupure progressive d’allumage. |
| **Transition** | **Immediate** applique toute la correction dès l’entrée dans la plage. **Progressive** augmente la correction avec le régime jusqu’à sa pleine valeur 32 tr/min avant la coupure. Avec une plage de 32 tr/min, l’effet est immédiat. |

## Vérifier un enregistrement

Dans **Données en temps réel**, choisissez la définition MS41 fournie et sélectionnez **Limiteur**. Cette action remplace la sélection de canaux. Ajoutez ensuite les canaux supplémentaires souhaités. Activez **Enregistrer au format CSV**, cliquez sur **Démarrer l’acquisition**, puis sur **Arrêt** une fois l’essai terminé.

- **Le Launch ne s’arme pas ?** Comparez l’état de l’interrupteur, la vitesse et l’ouverture du papillon aux trois conditions d’armement. Vérifiez l’état du Launch, les défauts du signal de vitesse et la protection thermique.
- **La coupure commence ou cesse à un moment inattendu ?** Comparez le régime, les deux demandes de coupure, les paliers de coupure d’injection et l’état de la protection thermique. Vérifiez quel limiteur est actif avant de modifier l’hystérésis.
- **L’avance ou l’injection semble inchangée ?** Vérifiez la source de la consigne d’avance et l’état de la correction de carburant. La coupure partielle seule n’active pas cette correction. Les canaux enregistrés montrent les décisions du calculateur aux instants de mesure. Ils ne permettent ni de confirmer l’instant réel de l’allumage ni de compter chaque étincelle supprimée.

**USAGE RÉSERVÉ AU HORS-ROUTE, À LA COMPÉTITION, À LA RECHERCHE ET AUX ESSAIS SUR BANC.**

Copyright (C) 2026 CAATZ. Licence GNU GPL version 3 (GPL-3.0-only).
