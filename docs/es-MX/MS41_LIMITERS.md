# Guía rápida de MS41 · Ignition Cut V33 y Launch Control V30

**Windows Beta 23 · MS41.0, MS41.1, MS41.2 y MS41.3 SS1v2**

> **FUNCIONES ALTAMENTE EXPERIMENTALES.** Las pruebas en vehículo siguen incompletas. Mantenga activas las protecciones originales de la ECU. **No use el corte de encendido con convertidores catalíticos instalados.** La inyección puede continuar durante el corte de chispa. El combustible sin quemar puede dañar el sistema de escape. Los ejemplos solo ilustran cómo funcionan los controles. No son ajustes recomendados para su motor.

## Elija qué quiere limitar

| Objetivo | En Parches |
| --- | --- |
| Solo el limitador principal de RPM | Seleccione **Corte de encendido**. Elija **Siempre activo (limitador de RPM)** o una entrada de interruptor que ya haya verificado. Deje Launch desactivado. |
| Solo Launch | Seleccione **Control de Lanzamiento / Paso 2**. La aplicación también selecciona **Corte de encendido**. Deje la **Entrada del interruptor** del limitador principal en **Desactivado**. Elija el modo y el tipo de corte de Launch. |
| Ambos | Configure cada parche por separado. Revise los dos límites de RPM y las entradas asignadas. Un mismo interruptor puede activar ambos limitadores. |

1. Guarde un respaldo completo verificado y una copia de sus ajustes actuales. En **Parches**, use **Cargar archivo BIN base…** o **Leer imagen base de la ECU**. La imagen debe ser compatible y estar completa (256 KiB). Verifique el firmware y la revisión en **Detalles**.
2. Seleccione los parches y pulse **Configurar** en cada uno. En **Revisar cambios** verá los valores redondeados. Confirme los ajustes y use **Guardar en Bins…** para generar una imagen aparte. Un asterisco junto a **Configurar** indica que aún hay cambios pendientes.
3. Revise el registro de generación de la imagen y el BIN guardado. Para instalar o actualizar estos parches, haga una escritura completa con verificación. En MS41.1, la escritura también debe abarcar la zona baja extendida de la memoria de programa. Un checksum válido por sí solo no confirma que se haya escrito el parche.

**¿Va a actualizar?** Launch y el parche de corte de encendido que comparte con el limitador principal se actualizan juntos. Los anchos de pulso fijos de los inyectores se sustituyen por una **corrección de 0%**. Si la revisión anterior no incluía el corte progresivo o los límites de temperatura del refrigerante, esos ajustes quedan desactivados. Revise ambos limitadores antes de escribir. Si va a quitar los dos parches, quite primero Launch.

## Configure el corte de encendido

Estos controles se aplican al limitador principal y a Launch con **Tipo de corte → Encendido (corte compartido)**. Cada uno tiene sus propios ajustes. Las RPM se ajustan en pasos de 32 RPM.

| Control | Qué cambia |
| --- | --- |
| **Entrada del interruptor** | Para el limitador principal, elija **Desactivado**, **Siempre activo** o un interruptor conectado al pin 80, 81 u 82. Verifique la señal real antes de usar un pin. Para deshabilitar el limitador, elija **Desactivado**. Un valor de cero RPM cuenta como umbral de corte. |
| **Límite de velocidad de rotación (RPM)** / **RPM de corte suave** | Aquí comienza el corte total de chispa. En Launch, el campo se llama **RPM de corte suave** incluso en modo de encendido. **Corte brusco de RPM** no tiene efecto en este modo. |
| **Rango de corte progresivo** | Define cuántas RPM antes del límite empieza el corte parcial. Cuanto mayor sea el rango, antes empieza. Elija de 32 a 512 RPM, siempre por debajo del valor del límite. Con cero se pasa directamente al corte total. |
| **Corte progresivo máximo** | Define la proporción máxima de chispas que se omiten un paso antes del corte total. Elija de 1/17 a 16/17 de las chispas que se pueden omitir. El valor predeterminado es 6/17 (35.3%). A mayor valor, se omiten más chispas. El corte total sigue empezando al alcanzar el límite. |
| **Histéresis de la velocidad de rotación (RPM)** / **Histéresis de RPM del encendido** | El corte total termina solo cuando las RPM bajan del límite menos la histéresis. Un valor mayor prolonga el corte total. Si el valor es cero, igual al límite o mayor que este, no hay histéresis. El corte parcial puede seguir activo al bajar las RPM. |
| **Spark-cut fuel correction** | Aumenta o reduce hasta un 80% la cantidad de combustible calculada para cada banco, antes de sumar el retardo de apertura del inyector. Cero conserva la inyección normal. Solo se aplica durante el corte total de chispa. El parche no limita el ancho de pulso. Revise la capacidad y el ciclo de trabajo de los inyectores antes de agregar combustible. |
| **Temperatura máxima del refrigerante** | Está desactivada de forma predeterminada. Puede ajustarla de 0 a 135 °C en pasos de 0.75 °C. Si se alcanza el umbral o se detecta una falla en la señal de temperatura, ese limitador deja de solicitar el corte de chispa, los cambios de avance y la corrección de combustible. Launch ignora este ajuste en modo de corte de combustible. |

**Ejemplo.** Con un límite de 6,816 RPM, un rango de 192 RPM y un máximo de 6/17, el corte parcial empieza a 6,624 RPM y omite 1/17 de las chispas. La proporción llega a 6/17 a las 6,784 RPM y a 6,816 RPM empieza el corte total. Con 96 RPM de histéresis, el corte total termina **por debajo de 6,720 RPM**. En pasos de 32 RPM, el primer valor posible es 6,688 RPM.

Edite la curva de corte progresivo en la aplicación. Si aparece un aviso de que la curva no coincide, abra **Revisar cambios** sin hacer otros ajustes y confirme la reparación. El XML incluido no contiene la curva. Si ambos limitadores de encendido cumplen las condiciones, el límite más bajo determina la progresión del corte. En caso de empate, tiene prioridad el limitador principal. Durante el corte total, Launch tiene prioridad para la corrección de combustible. Mientras Launch corta combustible, se suspenden ambas correcciones.

## Configure Launch

| Control | Qué cambia |
| --- | --- |
| **Interruptor / modo** | **Desactivado** deshabilita Launch. **Siempre (sin interruptor)** sigue tomando en cuenta la velocidad y la apertura del acelerador. Si usa un interruptor, elija el pin al que está conectado, 80, 81 u 82. |
| **Polaridad del embrague** | Si usa una entrada física, elija **Nivel activo** si al pisar el embrague la señal marca 5 V o **Nivel bajo activo** si marca 0 V. Verifique la señal con el pedal suelto y pisado. |
| **Desactivación de Launch** | **Mantener al arrancar** (opción predeterminada) mantiene Launch armado al soltar el interruptor. **Desactivar al soltar** lo desarma en la siguiente lectura de la entrada. En ambos modos, soltar el interruptor puede cancelar el ajuste opcional de avance de Launch. La inyección puede seguir restableciéndose. |
| **Velocidad de armado** | Launch solo se puede armar o volver a armar **por debajo** de esta velocidad. Ajústela a 1 km/h para exigir que la ECU indique 0 km/h. |
| **Velocidad máxima** | Debe superar la velocidad de armado. Launch se desarma **al alcanzar o superar** esta velocidad. Entre ambas velocidades puede seguir armado, pero no puede volver a armarse. |
| **Acelerador mínimo** | Para armar Launch, la apertura del acelerador debe alcanzar este valor. Si baja de ese punto, Launch se desarma. Compare el ajuste con el porcentaje de apertura que indica la ECU. |
| **Tipo de corte** | **Encendido (corte compartido)** usa los ajustes de chispa anteriores. **Combustible (limitador original)** usa el limitador de inyección por etapas de la ECU y los ajustes de la siguiente sección. |

**Si Launch se desactiva, las RPM pueden superar el límite de Launch.** Una falla detectada en la señal de velocidad puede desarmar Launch incluso con el vehículo detenido y las RPM sostenidas. La protección por temperatura desarma Launch en modo de encendido incluso con **Mantener al arrancar**. El limitador principal independiente o el límite normal de la ECU pueden seguir actuando. Si se activa la protección por temperatura, el refrigerante debe enfriarse al menos 3 °C por debajo del umbral y las RPM deben bajar de todos los rangos activos. Al arrancar y después de una falla del sensor se requieren dos lecturas válidas. Launch debe volver a cumplir las condiciones de armado.

### Solo para Launch con corte de combustible

- **RPM de corte suave** inicia el corte de combustible por etapas. Se aplica el valor más bajo entre el ajuste de Launch y el límite suave normal de la ECU.
- **Corte brusco de RPM** acelera el corte por etapas. **Automático** solicita el corte brusco 96 RPM por encima del corte suave. El límite brusco normal de la ECU fija su propio tope de forma independiente. Reducir este ajuste no cambia el umbral suave ni corta la inyección de todos los cilindros de golpe.
- **Histéresis de combustible B** inicia el retorno gradual de la inyección cuando las RPM bajan del límite suave efectivo menos B. **Histéresis de combustible A** cancela las etapas de corte restantes cuando las RPM bajan del límite suave efectivo menos A. **Seguir el modelo original** usa el ajuste correspondiente de su calibración. A tiene prioridad. Para que haya una etapa de retorno gradual por separado, B debe ser menor que A. Mantenga al menos uno de los dos valores por debajo del límite suave efectivo.

**Ejemplo.** Con un límite suave efectivo de 4,000 RPM y B en 64, la inyección empieza a regresar gradualmente por debajo de 3,936 RPM. Con A en 160, las etapas restantes se cancelan por debajo de 3,840 RPM. El limitador normal de la ECU puede tomar el control del retorno de la inyección.

## Ajuste el avance por separado

| Control | Qué cambia |
| --- | --- |
| **Spark-cut timing** / **Fuel-cut timing** | Ajustan el avance durante el corte de chispa o de combustible. **Desactivado** conserva el avance original. **Relative** resta grados al avance que calcula la ECU con sus protecciones. **Absolute** fija un tope de avance. En modo de combustible, el ajuste se aplica de inmediato al alcanzar el primer umbral que corresponda, suave o brusco. Armar Launch por sí solo no cambia el avance. |
| **Relative retard** | El retardo relativo resta de 0.375° a 24°. Con 18° de avance y 6° de retardo, se solicitan 12°. |
| **Absolute cap** | El tope absoluto va de −23.625° a +24° antes del punto muerto superior (PMS). Un valor negativo indica grados después del PMS. Un tope de 12° reduce un avance de 18° a 12° y deja intacto uno de 9°. |
| **Timing range** | Define cuántas RPM antes del corte total de chispa empieza a cambiar el avance. Elija al menos 32 RPM y menos que las RPM de corte. Este rango es independiente del corte progresivo de chispa. |
| **Transition** | **Immediate** aplica todo el ajuste de avance al entrar en el rango. **Progressive** lo aplica gradualmente conforme suben las RPM y alcanza el ajuste completo 32 RPM antes del corte. Con un rango de 32 RPM, el ajuste es inmediato. |

## Revise un registro

En **Datos en tiempo real**, elija la definición de MS41 incluida y seleccione **Limitador**. Esto reemplaza la selección de canales, así que agregue después los que le falten. Active **Guardar en CSV**, pulse **Iniciar adquisición** y, al terminar, **Detener**.

- **¿Launch no se arma?** Compare el estado del interruptor, la velocidad y la apertura del acelerador con las tres condiciones de armado. Revise el estado de Launch, las fallas de velocidad y la protección por temperatura del refrigerante.
- **¿El corte empieza o termina cuando no lo espera?** Compare las RPM, ambas solicitudes de corte, las etapas de corte de combustible y el estado del refrigerante. Verifique cuál limitador está activo antes de cambiar la histéresis.
- **¿No ve cambios en el avance o el combustible?** Revise el origen del avance y el estado de la corrección de combustible. El corte parcial por sí solo no activa la corrección. Las muestras del registro indican qué decidió la ECU. No permiten confirmar el ángulo real de encendido ni contar cada chispa omitida.

**SOLO PARA USO FUERA DE VÍAS PÚBLICAS, EN COMPETICIÓN, INVESTIGACIÓN Y PRUEBAS DE BANCO.**

Copyright (C) 2026 CAATZ. Licencia GNU GPL versión 3 (GPL-3.0-only).
