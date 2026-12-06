# Avis de tiers

Ce fichier enregistre les licences, les mentions de copyright et les conditions de redistribution pour les composants utilisés par BimmerStein ECU Tool 0.1.0b22. Les noms de runtime et de licence sont conservés ici pour identifier les composants correspondants et leurs conditions. Le propriétaire de la version doit confirmer les conditions de redistribution applicables avant la publication.

Les textes de licence exacts collectés pour l'environnement d'exécution figé sont fournis dans `THIRD_PARTY_LICENSES/`. Chaque fichier est copié à partir de l'environnement d'exécution installé ou du package, sauf si sa note d'origine indique le contraire. La version bêta publique sélectionne le chemin de licence GPLv3 PyQt5 gratuit.

## Environnement d'exécution figé

### CPython 3.14.6 et bibliothèques d'exécution natives

- Projet : Python Software Foundation CPython
- Utilisation : environnement d'exécution Python intégré et modules d'extension de la bibliothèque standard.
- Les fichiers figés incluent : `python314.dll`, `python3.dll`, `libcrypto-3.dll`, `libssl-3.dll`, `libffi-8.dll`, `_zstd.pyd`, et d'autres modules de la bibliothèque standard collectés à partir de l'environnement d'exécution Python installé.
- Matériel de licence : `THIRD_PARTY_LICENSES/Python-3.14.6-LICENSE.txt` et `THIRD_PARTY_LICENSES/Python-3.14.6-INCORPORATED-SOFTWARE-NOTICES.rst.txt`

Le premier fichier enregistré est une copie identique en octets de l'interpréteur CPython 3.14.6 pour Windows `LICENSE.txt`. Le deuxième est une copie identique en octets de la documentation source de la licence de CPython ; il fournit les mentions explicites des logiciels intégrés pour OpenSSL, libffi, Zstandard et pyzstd, que le fichier Windows compact ne mentionne pas individuellement. Le runtime de compilation inspecté indique OpenSSL 3.5.7 et Zstandard 1.5.7. La version exacte de libffi n'est pas exposée par le runtime local ; `libffi-8.dll` identifie uniquement son ABI.

### PyQt5 5.15.11

- Projet : Riverbank Computing PyQt5
- Métadonnées du paquet installées : GPL version 3 ou une licence commerciale Riverbank
- Utilisation : interface utilisateur de bureau ; incluse dans les packages Windows compilés.

La version bêta publique utilise l'édition gratuite de PyQt5, sous la licence GPLv3, et l'application est distribuée sous la licence GNU GPL version 3 (`GPL-3.0-only`). La licence complète de l'application est fournie avec `LICENSE.txt` ; le matériel de licence associé à la bibliothèque Qt contient également le texte de la GPLv3. Une version propriétaire de l'application nécessiterait une licence commerciale PyQt appropriée et une revue séparée des licences des dépendances.

### Qt 5.15.2 provenant du package PyQt5-Qt5

- Projet : Environnement d'exécution Qt distribué avec le package PyQt5 installé
- Métadonnées du paquet installées : LGPL version 3
- Utilisation : Bibliothèques et plugins Qt intégrés à l'application Windows.
- Matériel de licence : `THIRD_PARTY_LICENSES/Qt-5.15.2-LICENSE.txt`

Le fichier de roue (wheel) contient les textes GPLv3 et LGPLv3 fournis par la distribution PyQt5-Qt5 installée 5.15.2. Le fichier de roue ne fournit pas d'arborescence distincte de fichiers d'attribution des composants Qt. Confirmez le chemin de distribution Qt/PyQt sélectionné et tous les avis concernant les composants supplémentaires ou les obligations de code source correspondant avant la publication.

### PyQt5-sip 12.18.0

- Projet : Module d'exécution PyQt5 SIP
- Métadonnées du paquet installées : BSD-2-Clause
- Utilisation : Prise en charge des liaisons Python/Qt intégrée à l'application Windows.
- Matériel de licence : `THIRD_PARTY_LICENSES/PyQt5-sip-12.18.0-BSD-2-Clause.txt`

### pyserial 3.5

- Projet : pySerial
- Déclaration de la source installée : BSD-3-Clause, copyright 2001-2020 Chris Liechti
- Utilisation : chemins de secours série normaux
- Matériel de licence : `THIRD_PARTY_LICENSES/pyserial-3.5-BSD-3-Clause.txt`

Le paquet wheel de pyserial 3.5 installé ne contient pas de fichier de licence distinct. Le texte BSD-3-Clause inclus reprend le titulaire des droits et l’identifiant SPDX déclarés dans le fichier installé `serial/__init__.py`. Cette limite de traçabilité est documentée, car le texte ne provient pas d’un fichier identique, octet pour octet, à celui du paquet wheel.

### PyUSB 1.3.1

- Projet : PyUSB
- Métadonnées du paquet installées : BSD-3-Clause
- Utilisation : API USB multiplateforme pour le backend natif CH341A
- Matériel de licence : `THIRD_PARTY_LICENSES/PyUSB-1.3.1-BSD-3-Clause.txt`

La licence suivie est une copie identique en octets du fichier wheel PyUSB 1.3.1.

### libusb1 3.4.0 et libusb 1.0.29

- Projet : python-libusb1 et sa bibliothèque partagée libusb intégrée
- Métadonnées du paquet installé : LGPL-2.1-or-later
- Utilisation : fournit le `usb1/libusb-1.0.dll` remplaçable utilisé par PyUSB dans le code source Windows et les applications précompilées.
- Matériel de licence : `THIRD_PARTY_LICENSES/libusb1-3.4.0-COPYING.txt` et `THIRD_PARTY_LICENSES/libusb1-3.4.0-COPYING.LESSER.txt`

Les textes suivis sont des copies identiques en octets des fichiers wheel libusb1 3.4.0 Windows x64 et x86. Le package n'installe ni ne remplace un pilote de périphérique. Un périphérique USB non HID a toujours besoin d'une liaison Windows compatible avec libusb, telle que WinUSB ou libusbK, avant que PyUSB puisse l'ouvrir.

### Environnement d'exécution Nuitka 4.1.3

- Projet : Nuitka par Kay Hayen
- Métadonnées du compilateur installées : GNU Affero General Public License version 3
- Utilisation : compilateur et code d'exécution intégrés dans l'exécutable Nuitka.
- Matériel de licence : `THIRD_PARTY_LICENSES/Nuitka-4.1.3-LICENSE-RUNTIME.txt`

Le compilateur Nuitka lui-même n'est pas inclus. L'exception de la bibliothèque d'exécution de Nuitka est une permission supplémentaire sous AGPLv3 pour le code cible produit par son processus de compilation. Le texte suivi est une copie identique en octets de la distribution Nuitka 4.1.3 installée. L'application reste distribuée sous `GPL-3.0-only` ; cette exception ne modifie pas la licence du projet.

### Bibliothèque d'exécution Microsoft Visual C++

- Fichiers figés : `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `MSVCP140.dll`, et `MSVCP140_1.dll` dans le répertoire d'exécution local de l'application. `VCRUNTIME140_1.dll` est requis uniquement pour x64.
- Les fichiers VCRUNTIME proviennent de CPython 3.14.6. Les fichiers MSVCP et les bibliothèques associées sont copiés à l’identique depuis le redistribuable Microsoft Visual C++ correspondant à l’architecture cible. Les métadonnées mentionnent également `CONCRT140.dll` lorsque cette bibliothèque est fournie avec l’application.
- Déploiement : application locale dans le package portable Windows x64 et x86 ; les utilisateurs n'ont pas besoin d'installer un runtime Visual C++ séparé.

La licence CPython incluse comprend sa section "Conditions supplémentaires pour cette version binaire Windows". Elle identifie le code redistribuable Microsoft, autorise la redistribution de la version Windows de Python sous réserve de ses conditions indiquées, et est livrée sans modification dans `THIRD_PARTY_LICENSES/Python-3.14.6-LICENSE.txt`. La version est uniquement pour Windows, ne modifie pas les mentions Microsoft, ne prétend pas avoir l'approbation de Microsoft, et enregistre la valeur SHA-256 exacte de chaque fichier d'exécution VC++ local à l'application dans `RELEASE-METADATA.json`. Le vérificateur de package rejette tout fichier d'exécution qui manque ou diffère du fichier original de la dépendance correspondante.

## Remarques de l'installateur

Le programme d'installation compilé conserve les avis intégrés par son compilateur non modifié. Le compilateur lui-même n'est pas inclus en tant qu'application autonome.

## Pilotes et logiciels externes

### FTDI D2XX

BimmerStein ECU Tool peut appeler directement le pilote FTDI D2XX installé dans le système. Le projet n'a pas besoin d'un package Python D2XX et ne regroupe pas intentionnellement `ftd2xx.dll`. Si la DLL est redistribuée à l'avenir, consultez d'abord les conditions de redistribution actuelles de FTDI.

## Données de définition

La distribution inclut `BimmerStein MS41 Patch Definitions.xml` et `BimmerStein MS41 Logger Definitions.xml`. Ces fichiers sont générés à partir des descripteurs de correctifs du projet et des correspondances vérifiées de l’enregistreur pour les logiciels de calibration et d’acquisition compatibles. L’analyseur de ROM permet également d’importer des définitions XML MS41 choisies par l’utilisateur. Il en conserve une copie enregistrée à usage privé dans le dossier local des données de l’application. La licence GPLv3 de l’application ne couvre pas les données importées séparément.

## Marques déposées et indépendance

Les noms BMW, FTDI, libusb, Microsoft, Nuitka, Python, PyQt, PyUSB, Qt, pySerial et OpenSSL appartiennent à leurs propriétaires respectifs. BimmerStein ECU Tool est un logiciel indépendant et n'est affilié à aucun de ces projets ou entreprises, ni n'est approuvé par ceux-ci.
