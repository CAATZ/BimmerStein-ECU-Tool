# MS41 Sauvegarde et édition de la mémoire EEPROM

MS41.0, MS41.1, MS41.2 et MS41.3 utilisent une **EEPROM 24C04 de 512 octets**. Elle stocke les valeurs apprises, l'historique des diagnostics, les compteurs et les enregistrements d'identité/de codage spécifiques à la famille. Ce n'est pas un autre fichier de calibration.

## Lisez et inspectez

L'onglet **EEPROM** comporte un panneau d'image chargée, les commandes **ECU Agent** et les commandes **CH341A Programmeur**. Les deux systèmes d'écriture utilisent l'image affichée.

- **Agent du calculateur** lit l’EEPROM physique à l’aide d’un chargeur Soft-BSL compatible installé sur le calculateur. L’agent EEPROM temporaire n’efface ni ne programme la mémoire flash.
- **Programmeur CH341A** lit la puce via le programmeur connecté séparément. Suivez la procédure de câblage requise pour un appareil non alimenté.
- **Ouvrir un fichier EEPROM** ou une entrée EEPROM dans **Fichiers BIN** charge une sauvegarde existante sans communiquer avec un calculateur.

Les lectures réussies sont archivées dans les fichiers Bins avant qu'une copie supplémentaire optionnelle ne vous soit proposée. Conservez les sauvegardes originales en privé : elles peuvent contenir des données d'identification du véhicule.

Un fichier d'une taille de 512 octet n'est pas nécessairement une capture physique complète. Certains miroirs de RAM sont complétés à cette longueur et omettent la fin de démarrage/identité. L'inspecteur avertit des éventuels remplissages et ne considère pas cette fin comme des données valides. Les captures uniformes et les miroirs remplis ne sont pas acceptés comme cibles d'écriture physiques.

## Modifier une sauvegarde

**Gestionnaire EEPROM** fournit des champs décodés, une vue Hexadécimale, des grilles de détection de cliquetis, annuler/refaire et des comparaisons. Sélectionnez la famille de calculateurs correcte : les emplacements d'enregistrement et les vérifications diffèrent entre les familles.

Les valeurs nommées utilisent les unités établies lorsque cela est possible. Les champs inconnus restent en format brut ; les valeurs stockées ne doivent pas nécessairement décrire l'état actuel du calculateur. Les étiquettes inférées sont identifiées dans l'éditeur. Ne modifiez pas un état inconnu simplement pour effacer un avertissement ou pour qu'un contrôle réussisse.

**Réparation des contrôles sélectionnés :** cette fonction répare uniquement les enregistrements pris en charge sélectionnés. **Mise à jour des contrôles pour les enregistrements modifiés :** cette fonction met à jour les contrôles pour les données modifiées. Aucune de ces opérations ne garantit que les données elles-mêmes sont valides. L'application des modifications met à jour l'image chargée, et non la mémoire EEPROM physique. Enregistrez une copie modifiée distincte avant de choisir une action d'écriture.

Le raccourci de transmission modifie le sélecteur stocké spécifique à la famille et sa vérification d'enregistrement, tout en préservant les bits non liés. Que le calculateur utilise ce sélecteur dépend également de la configuration du firmware correspondante ; il ne s'agit pas d'une conversion complète de la transmission du véhicule.

## Écriture et restauration

**Écrire l'image chargée** nécessite une confirmation explicite **WRITE EEPROM**. L'application lit et enregistre l'image originale, valide les enregistrements modifiés, écrit uniquement les octets requis et vérifie le résultat complet. Les enregistrements vérifiés connus ont leur charge utile écrite avant leurs valeurs de vérification finales.

Si une écriture ou une réponse est incertaine, maintenez l'alimentation du calculateur et l'application ouverte. La session de l'agent actif vérifie la mémoire EEPROM actuelle par rapport à l'original sauvegardé et à la configuration cible préparée. Reprenez uniquement via l'action de récupération proposée ; ne démarrez pas une nouvelle écriture ni ne vous reconnectez indépendamment.

**Récupération du calculateur avec "seed"** et **Restauration de l'état "pre-seed"** sont des actions de programmation distinctes pour les enregistrements d'état de démarrage établis. La restauration utilise l'état original enregistré plutôt que de le deviner. Elles ne remplacent pas une sauvegarde complète de la mémoire EEPROM.

Normal : la programmation ROM et la greffe d'identité n'écrivent pas la mémoire EEPROM. Une écriture réussie de la mémoire EEPROM ne garantit pas non plus que l'image de programmation ou la configuration du véhicule soient correctes. Suivez les instructions de l'application concernant la finalisation et l'allumage.

La validation hors ligne ne garantit pas le comportement électrique ni l'adéquation de valeurs arbitraires modifiées sur un calculateur physique. Conservez une sauvegarde originale vérifiée et une méthode de récupération à disposition.
