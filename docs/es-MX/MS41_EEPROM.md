# MS41 Copia de seguridad y edición de EEPROM

MS41.0, MS41.1, MS41.2 y MS41.3 utilizan una **EEPROM de 24C04 de 512 bytes**. Almacena valores aprendidos, historial de diagnóstico, contadores y registros de identidad/codificación específicos de la familia. No es otro archivo de calibración.

## Leer e inspeccionar

La pestaña **EEPROM** tiene un panel de imagen cargada, controles de **Agente de la ECU** y controles de **CH341A Programador**. Ambos escritores utilizan la imagen mostrada.

- **Agente de la ECU** lee la EEPROM física mediante un cargador Soft-BSL compatible instalado en la ECU. El agente temporal de EEPROM no borra ni programa la memoria flash.
- **CH341A Programador** lee el chip a través del programador conectado por separado. Siga el procedimiento de cableado requerido para dispositivos sin alimentación.
- **Abrir archivo EEPROM** o una entrada de EEPROM en **Archivos BIN** carga una copia de seguridad existente sin comunicarse con una ECU.

Las lecturas exitosas se archivan en Bins antes de ofrecer una copia adicional opcional. Mantenga las copias de seguridad originales privadas: pueden contener datos de identificación del vehículo.

Un archivo de 512 byte no es necesariamente una captura física completa. Algunos espejos de RAM se rellenan hasta esa longitud y omiten la cola de arranque/identidad. El inspector advierte sobre posibles rellenos y no interpreta esa cola como datos válidos. Las capturas uniformes y los espejos rellenados no se aceptan como objetivos de escritura física.

## Editar una copia de seguridad

**Administrador de EEPROM:** proporciona campos decodificados, una vista hexadecimal, cuadrículas de detonación aprendidas, deshacer/rehacer y comparaciones. Seleccione la familia de ECU correcta: las ubicaciones de registro y las comprobaciones varían entre familias.

Los valores con nombre utilizan unidades establecidas cuando están disponibles. Los campos desconocidos permanecen sin formato; los valores almacenados no deben describir el estado actual de la ECU. Las etiquetas inferidas se identifican en el editor. No edite un estado desconocido simplemente para eliminar una advertencia o hacer que una verificación pase.

**Reparar verificaciones seleccionadas:** solo repara los registros soportados seleccionados. **Actualizar verificaciones para registros editados:** actualiza las verificaciones para las cargas útiles modificadas. Ninguna de estas operaciones garantiza que la carga útil en sí sea válida. Aplicar cambios actualiza la imagen cargada, no la EEPROM física. Guarde una copia editada separada antes de elegir una acción de escritura.

El acceso directo a la transmisión modifica el selector almacenado específico de la familia y su verificación de registro, al tiempo que conserva los bits no relacionados. Si la ECU utiliza ese selector también depende de la configuración de firmware correspondiente; no es una conversión completa de la transmisión del vehículo.

## Escribir y recuperar

**Escribir imagen cargada** requiere una confirmación **WRITE EEPROM** explícita. La aplicación lee y guarda la imagen original, valida los registros modificados, escribe solo los bytes necesarios y verifica el resultado completo. Los registros verificados conocidos tienen su carga útil escrita antes de sus valores de verificación finales.

Si una escritura o respuesta es incierta, mantenga la ECU alimentada y la aplicación abierta. La sesión del agente activo verifica la EEPROM actual contra la original guardada y el objetivo preparado. Reanude solo a través de la acción de recuperación ofrecida; no inicie otra escritura ni se vuelva a conectar de forma independiente.

**Recuperación de la ECU con semilla** y **Restaurar estado pre-semilla** son acciones de programación separadas para registros de estado de arranque establecidos. Restaurar utiliza el estado original guardado en lugar de adivinarlo. No reemplazan una copia de seguridad completa de la EEPROM.

Normal: La programación de la ROM y la clonación de la identidad no escriben la EEPROM. Una escritura exitosa de la EEPROM tampoco garantiza que una imagen de flash o la codificación del vehículo sean correctas. Siga las instrucciones de finalización y encendido de la aplicación.

La validación sin conexión no establece el comportamiento eléctrico ni la idoneidad de valores editados arbitrarios en una ECU física. Mantenga una copia de seguridad original verificada y un método de recuperación disponibles.
