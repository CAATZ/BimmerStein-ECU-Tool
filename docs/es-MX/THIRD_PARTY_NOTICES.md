# Avisos de terceros

Este archivo registra las licencias, la atribución de derechos de autor y las condiciones de redistribución para los componentes utilizados por BimmerStein ECU Tool 0.1.0b21. Los nombres de ejecución y licencia se conservan aquí para identificar los componentes correspondientes y sus términos. El propietario de la versión debe confirmar las condiciones de redistribución aplicables antes de la publicación.

Los textos de licencia exactos recopilados para el entorno de ejecución fijo se incluyen en `THIRD_PARTY_LICENSES/`. Cada archivo se copia de la versión instalada del entorno de ejecución o del paquete, a menos que su nota de origen indique lo contrario. La versión beta pública selecciona la ruta de licencia gratuita GPLv3 PyQt5.

## Entorno de ejecución congelado

### CPython 3.14.6 y bibliotecas de tiempo de ejecución nativas

- Proyecto: Python Software Foundation CPython
- Uso: tiempo de ejecución de Python integrado y módulos de extensión de la biblioteca estándar.
- Los archivos congelados incluyen: `python314.dll`, `python3.dll`, `libcrypto-3.dll`, `libssl-3.dll`, `libffi-8.dll`, `_zstd.pyd` y otros módulos de la biblioteca estándar recopilados del entorno de ejecución de Python instalado.
- Material de licencia: `THIRD_PARTY_LICENSES/Python-3.14.6-LICENSE.txt` y `THIRD_PARTY_LICENSES/Python-3.14.6-INCORPORATED-SOFTWARE-NOTICES.rst.txt`

El primer archivo rastreado es una copia idéntica en bytes de la versión instalada de CPython 3.14.6 para Windows `LICENSE.txt`. El segundo es una copia idéntica en bytes de la documentación de la licencia de CPython; proporciona los encabezados y avisos explícitos del software incorporado para OpenSSL, libffi, Zstandard y pyzstd que el archivo compacto de Windows no etiqueta individualmente. El entorno de ejecución de compilación inspeccionado informa de OpenSSL 3.5.7 y Zstandard 1.5.7. La versión exacta de libffi no se expone por el entorno de ejecución local; `libffi-8.dll` solo identifica su ABI.

### PyQt5 5.15.11

- Proyecto: Riverbank Computing PyQt5
- Metadatos del paquete instalados: GPL version 3 o una licencia comercial de Riverbank
- Uso: interfaz de usuario de escritorio; incluida en los paquetes de Windows compilados.

La versión beta pública utiliza la edición gratuita de PyQt5 bajo la licencia GPLv3, y la aplicación se distribuye bajo la licencia GNU GPL versión 3 (`GPL-3.0-only`). La licencia completa de la aplicación se incluye como `LICENSE.txt`; el material de licencia asociado al componente Qt también contiene el texto de la GPLv3. Una futura versión propietaria requeriría una licencia comercial de PyQt adecuada y una revisión separada de las licencias de las dependencias.

### Qt 5.15.2 del paquete PyQt5-Qt5

- Proyecto: Tiempo de ejecución de Qt distribuido con el paquete PyQt5 instalado
- Metadatos del paquete instalados: LGPL version 3
- Utilice: Bibliotecas y complementos de Qt incluidos en la aplicación de Windows.
- Material de licencia: `THIRD_PARTY_LICENSES/Qt-5.15.2-LICENSE.txt`

El paquete de la rueda rastreada contiene los textos GPLv3 y LGPLv3 proporcionados por la distribución PyQt5-Qt5 instalada 5.15.2. La rueda no proporciona un árbol separado de archivos de atribución de componentes de Qt. Confirme la ruta de la distribución de Qt/PyQt seleccionada y cualquier aviso de componente adicional u obligaciones de código fuente correspondiente antes de la publicación.

### PyQt5-sip 12.18.0

- Proyecto: Módulo de tiempo de ejecución PyQt5 SIP
- Metadatos del paquete instalados: Cláusula BSD-2
- Utilice: Soporte de enlace Python/Qt incluido en la aplicación de Windows.
- Material de licencia: `THIRD_PARTY_LICENSES/PyQt5-sip-12.18.0-BSD-2-Clause.txt`

### pyserial 3.5

- Proyecto: pySerial
- Declaración de origen instalada: BSD-3-Clause, copyright 2001-2020 Chris Liechti
- Uso: rutas de respaldo seriales normales
- Material de licencia: `THIRD_PARTY_LICENSES/pyserial-3.5-BSD-3-Clause.txt`

El paquete wheel instalado de pyserial 3.5 no incluye un archivo de licencia independiente. El texto BSD-3-Clause incluido se basa en el aviso de derechos de autor y el identificador SPDX declarados por el archivo instalado `serial/__init__.py`. Se documenta esta limitación de procedencia porque el texto no se obtuvo como un archivo idéntico, byte por byte, del paquete wheel.

### PyUSB 1.3.1

- Proyecto: PyUSB
- Metadatos del paquete instalados: Cláusula BSD-3
- Uso: API USB multiplataforma para el backend nativo CH341A
- Material de licencia: `THIRD_PARTY_LICENSES/PyUSB-1.3.1-BSD-3-Clause.txt`

La licencia rastreada es una copia idéntica en bytes del paquete PyUSB 1.3.1.

### libusb1 3.4.0 y libusb 1.0.29

- Proyecto: python-libusb1 y su biblioteca compartida libusb incluida
- Metadatos del paquete instalado: LGPL-2.1-or-later
- Uso: proporciona el `usb1/libusb-1.0.dll` reemplazable utilizado por PyUSB en el código fuente de Windows y las aplicaciones congeladas.
- Material de licencia: `THIRD_PARTY_LICENSES/libusb1-3.4.0-COPYING.txt` y `THIRD_PARTY_LICENSES/libusb1-3.4.0-COPYING.LESSER.txt`

Los textos rastreados son copias idénticas en bytes del paquete libusb1 3.4.0 para Windows x64 y x86. El paquete no instala ni reemplaza un controlador de dispositivo. Un dispositivo USB que no sea HID aún necesita un enlace de Windows compatible con libusb, como WinUSB o libusbK, antes de que PyUSB pueda abrirlo.

### Entorno de ejecución de Nuitka 4.1.3

- Proyecto: Nuitka por Kay Hayen
- Metadatos del compilador instalados: Licencia GNU Affero General Public version 3
- Uso: compilador de tiempo de compilación y código de ejecución vinculado al ejecutable de Nuitka.
- Material de licencia: `THIRD_PARTY_LICENSES/Nuitka-4.1.3-LICENSE-RUNTIME.txt`

El compilador Nuitka en sí mismo no está incluido. La Excepción de la Biblioteca de Ejecución de Nuitka es un permiso adicional bajo AGPLv3 para el código de destino producido por su proceso de compilación. El texto rastreado es una copia idéntica en bytes de la distribución Nuitka 4.1.3 instalada. La aplicación sigue distribuyéndose bajo `GPL-3.0-only`; la excepción no cambia la licencia del proyecto.

### Entorno de ejecución de Microsoft Visual C++

- Archivos congelados: `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `MSVCP140.dll` y `MSVCP140_1.dll` en el directorio de entorno de ejecución local de la aplicación. `VCRUNTIME140_1.dll` es necesario solo para x64.
- Los archivos VCRUNTIME provienen de CPython 3.14.6. Los archivos MSVCP y las bibliotecas auxiliares se copian sin modificaciones del paquete redistribuible de Microsoft Visual C++ para la arquitectura de destino. Los metadatos también incluyen `CONCRT140.dll` cuando se distribuye con la aplicación.
- Implementación: local a la aplicación en el paquete portátil de Windows x64 y x86; los usuarios no necesitan instalar un entorno de ejecución Visual C++ separado.

La licencia de CPython rastreada incluye su sección "Condiciones adicionales para esta compilación binaria de Windows". Identifica el código distribuible de Microsoft, permite la redistribución de la compilación de Python para Windows sujeto a sus condiciones enumeradas, y se envía sin cambios en `THIRD_PARTY_LICENSES/Python-3.14.6-LICENSE.txt`. La versión es solo para Windows, no altera los avisos de Microsoft, no afirma la aprobación de Microsoft y registra el SHA-256 exacto de cada archivo de entorno de ejecución VC++ local de la aplicación en `RELEASE-METADATA.json`. El verificador de paquetes rechaza cualquier archivo de entorno de ejecución que falte o que sea diferente de el archivo original de la dependencia correspondiente.

## Avisos del instalador

El instalador compilado conserva los avisos incrustados por su compilador sin modificar. El compilador en sí no se incluye como una aplicación independiente.

## Controladores y software externo

### FTDI D2XX

BimmerStein ECU Tool puede llamar directamente al controlador FTDI D2XX instalado en el sistema. El proyecto no necesita un paquete de Python D2XX y no incluye intencionalmente `ftd2xx.dll`. Si el DLL se redistribuye en el futuro, revise primero los términos de redistribución actuales de FTDI.

## Datos de definición

La distribución incluye `BimmerStein MS41 Patch Definitions.xml` y `BimmerStein MS41 Logger Definitions.xml`. Se generaron a partir de los descriptores de parches del proyecto y de las asignaciones verificadas del registrador para software compatible de calibración y registro. El Analizador de ROM también permite importar archivos XML de definiciones MS41 seleccionados por el usuario. Guarda una copia registrada de uso privado en la carpeta local de datos de la aplicación. La licencia GPLv3 de la aplicación no cubre los datos importados por separado.

## Marcas registradas e independencia

Los nombres BMW, FTDI, libusb, Microsoft, Nuitka, Python, PyQt, PyUSB, Qt, pySerial y OpenSSL pertenecen a sus respectivos propietarios. BimmerStein ECU Tool es un software independiente y no está afiliado ni respaldado por esos proyectos o empresas.
