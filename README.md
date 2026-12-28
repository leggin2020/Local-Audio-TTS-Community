![Local Audio TTS: escribe, escucha y clona tu voz en tu PC](docs/images/cover-es.png)

**Español** · [English](README.en.md)

# Local Audio TTS

Convierte texto en voz y clona voces en tu propia PC con Windows, sin internet, sin GPU y sin suscripciones. Incluye
22 voces en 9 idiomas y una interfaz en español e inglés.

La aplicación web, el instalador y el código son obra de **[OLLERDev](https://ollerdev.com)** y se publican como código
abierto para la comunidad. La voz la genera el modelo [NeuTTS Mini 1](https://huggingface.co/neuphonic/neutts-mini-1), de
Neuphonic.

## Qué puedes hacer

- **Leer textos en voz alta** en español, inglés, francés, alemán, italiano, portugués, japonés, coreano y chino. El audio
  empieza a sonar en menos de una décima de segundo y cada palabra se resalta mientras se lee.
- **Darle emoción.** Elige un estado de ánimo (feliz, emocionado, tierno, tranquilo, triste, enojado, sorprendido o susurro)
  para todo el texto o solo para una frase, y añade pausas, suspiros y risas donde quieras.
- **Clonar una voz** con 5 a 8 segundos de grabación, desde el micrófono o con un archivo WAV o MP3. Las voces clonadas
  quedan guardadas en tu PC.
- **Trabajar con textos largos**, de hasta 5,000 caracteres, que son unos 6 minutos de audio.
- **Descargar** el resultado en WAV o MP3.
- **Actualizar con un clic.** La aplicación avisa cuando hay una versión nueva y se actualiza sola, sin reinstalar nada.

![La aplicación leyendo un texto en español](docs/images/app-es.png)

## Requisitos

| | |
|---|---|
| Sistema | Windows 10 u 11 de 64 bits |
| Memoria | 16 GB de RAM. La aplicación usa entre 0.3 y 0.5 GB |
| Procesador | Intel o AMD con AVX2 (casi todos desde 2013 en Intel y 2015 en AMD). No necesita tarjeta gráfica |
| Disco | 1.5 GB libres durante la instalación; ocupa unos 450 MB |
| Internet | Para instalar y para buscar actualizaciones. Todo lo demás funciona sin conexión |
| Cuenta | Una cuenta gratuita de [Hugging Face](https://huggingface.co/join), que pide el autor del modelo |

No hace falta instalar Python ni ningún otro programa antes, ni tener permisos de administrador.

## Instalación

1. **Descarga el proyecto.** Abre
   [el repositorio](https://github.com/leggin2020/Local-Audio-TTS-Community), pulsa **Code** y luego **Download ZIP**.
2. **Extrae el ZIP.** Haz clic derecho sobre el archivo y elige **Extraer todo**. Usa una carpeta fija, por ejemplo
   `C:\LocalAudioTTS` o Documentos, porque la aplicación se queda ahí.
3. **Abre `Install.bat`** con doble clic. Si Windows muestra «Windows protegió su PC», pulsa **Más información** y
   **Ejecutar de todas formas**: aparece porque el instalador no está firmado, y puedes leer todo su código en la carpeta
   `installer`.
4. **Pulsa Instalar.** El instalador revisa el equipo, descarga solo lo que falta (unos 350 MB), prueba todo y abre la
   aplicación en tu navegador.

![El instalador con todas las comprobaciones aprobadas](docs/images/installer-es.png)

### Lo único que tienes que hacer tú

El modelo de voz es gratuito, pero Neuphonic pide aceptar su licencia. El instalador abre las páginas y te guía:

1. **Autoriza la descarga.** Inicia sesión en Hugging Face, o crea la cuenta, y escribe el código que muestra el
   instalador. Hugging Face enseña una lista amplia de permisos porque es el acceso de su herramienta oficial. El
   instalador lo usa solo para descargar el modelo y no lo guarda en tu PC. Puedes revocarlo cuando termine, en la
   configuración de tu cuenta.
2. **Acepta los términos del modelo.** Completa los dos campos y pulsa **Agree and access repository**. La aprobación es
   inmediata y la instalación continúa sola.

### Qué comprueba el instalador

| Grupo | Comprobaciones |
|---|---|
| Este equipo | Windows de 64 bits, procesador con AVX2, memoria, espacio en disco y permisos de la carpeta |
| Instalación | Python 3.12 propio, 21 componentes con versión fija y suma de verificación, acceso al modelo y archivos del modelo comprobados con las sumas de su autor |
| Pruebas | Las 22 voces en los 9 idiomas, una clonación de voz completa y la aplicación web de principio a fin |
| Listo para usar | Acceso directo en el escritorio |

Si algo falla, el punto queda en rojo con la explicación. Pulsa **Reintentar**: lo que ya se instaló no se repite. También
puedes abrir `Install.bat` más adelante para reparar la instalación.

## Uso diario

Abre el acceso directo **Local Audio TTS** del escritorio, o `Start Local Audio TTS.bat`. La aplicación se abre en
<http://127.0.0.1:7869>. Deja abierta la ventana negra mientras la usas y ciérrala para terminar.

### Emoción, pausas y risas

- **Estado de ánimo.** Pulsa uno debajo del texto y se aplica a todo. Si antes seleccionas una frase, se aplica solo a ella.
- **Insertar.** Los botones **Pausa**, **Suspiro** y **Risa** ponen una etiqueta donde está el cursor.
- **Escribirlo a mano.** Las etiquetas también se pueden teclear, en español o en inglés:

  ```text
  [sorprendido] ¿Ganamos? [feliz] ¡No me lo puedo creer! [pausa 1s] [tierno] Gracias por todo. [suspiro] [/tierno]
  ```

  Un ánimo dura hasta el siguiente, o hasta que lo cierres, como en `[feliz]¡Hola![/feliz]`.
- **Opciones avanzadas.** Intensidad del ánimo, pausas más cortas o más largas, y respiraciones suaves entre frases.

La primera vez que usas una voz con un ánimo, la aplicación tarda unos 3 segundos en prepararla; después es inmediata. También
funciona con tus voces clonadas. Los ánimos cambian la melodía, el ritmo y el brillo de la voz: dan vida a una lectura, pero no
sustituyen a un actor. Los suspiros y las respiraciones son sonidos que añade la aplicación. **Original** deja la voz como sale
del modelo.

### Clonar una voz

![Los tres pasos para clonar una voz](docs/images/clone-es.png)

1. Elige **Clonar una voz** y el idioma de la grabación.
2. Lee en voz alta la frase sugerida, o sube un audio y escribe exactamente lo que se dice en él.
3. Ponle un nombre y guárdala. Suena mejor en el idioma de la grabación, aunque puede hablar los nueve.

Clona solo tu propia voz o la de alguien que te haya dado permiso.

### Actualizar

![El aviso de una versión nueva, con el botón Actualizar ahora](docs/images/update-es.png)

Cuando hay una versión nueva en este repositorio, la aplicación lo avisa al abrirse, o en unas horas si ya está abierta.
Pulsa **Actualizar ahora** y ella hace el resto:

1. Descarga la versión nueva mientras sigues trabajando. Si cambió algún componente, baja solo ese.
2. La prueba en tu PC. Si algo falla, te lo dice y sigues con la versión que tenías.
3. Se reinicia y la página vuelve sola, con el texto que estabas escribiendo.

Suele tardar menos de un minuto. Tus voces clonadas, tus ajustes y el modelo no se tocan; la lista de audios de la sesión sí
se borra, así que descarga antes los que quieras guardar. Si una versión trae un modelo de voz nuevo, se abre el instalador
para descargarlo.

La versión que tienes aparece al pie de la página. Púlsala para buscar actualizaciones en ese momento o para desactivar la
búsqueda automática.

**¿Tu copia no muestra la versión al pie?** Es anterior a esta función. Actualízala a mano una sola vez: cierra la
aplicación, descarga el ZIP y copia su contenido sobre tu carpeta, reemplazando los archivos. Se conservan tus voces y el
modelo, y desde entonces se actualiza con el botón.

## Rendimiento

Medido en un Intel Core i5-1035G1 de 4 núcleos con 16 GB de RAM, sin tarjeta gráfica:

| | |
|---|---|
| Primer sonido | 0.04 a 0.08 segundos |
| Velocidad | De 8 a 12 veces más rápido que el tiempo real; de 6 a 11 en japonés, coreano y chino |
| Memoria | Unos 320 MB en uso normal y hasta 480 MB tras usar muchas voces y ánimos |

Usa 4 hilos del procesador. Para dejar más capacidad a otros programas, ejecuta
`"Start Local Audio TTS.bat" --threads 2`, que conserva cerca del 90 % de la velocidad.

## Solución de problemas

| Problema | Solución |
|---|---|
| El instalador pide extraer el ZIP | Lo abriste desde dentro del ZIP. Extrae todo primero |
| No hay conexión con github.com, pypi.org o huggingface.co | Revisa internet. En una red de empresa, pide que permitan esos sitios |
| Moviste la carpeta y ya no abre | Abre `Install.bat` y pulsa Instalar: repara el entorno |
| «Port 7869 is in use» | Otro programa usa ese puerto. Ejecuta `"Start Local Audio TTS.bat" --port 7870` |
| El micrófono no graba | Permite el micrófono en el navegador y en Configuración de Windows, Privacidad y seguridad, Micrófono |
| Una actualización no termina | El aviso dice por qué, y los detalles quedan en `.update\update.log`. Si la aplicación ya no abre, descarga el ZIP y copia su contenido sobre tu carpeta: conservas tus voces y el modelo |
| Cambiaste algún archivo de la aplicación | La actualización lo reemplaza, pero guarda el tuyo en `.update\previous` hasta la siguiente |
| La voz clonada suena mal | Graba en un lugar silencioso, de 5 a 8 segundos, y revisa que el texto coincida palabra por palabra |
| La ventana del instalador no aparece | En una terminal, ejecuta `Install.bat --console` para verlo como texto. Los detalles quedan en `.tools\install.log` |

**Otra PC sin cuenta de Hugging Face:** copia también la carpeta `models` y el instalador no pedirá la cuenta.

**Desinstalar:** borra la carpeta y el acceso directo. No queda nada más en el sistema.

## Privacidad

Los textos, las grabaciones y los audios no salen de tu PC. El servidor solo responde a tu propio equipo y rechaza
peticiones de otras páginas. Los informes de uso de NeuTTS están desactivados. Las voces clonadas se guardan en
`data\voices` hasta que las elimines, sin la grabación original, y los audios generados solo están en memoria.

La única conexión que hace la aplicación es con GitHub, para preguntar cuál es la última versión y descargarla cuando tú lo
pides. No envía nada tuyo; como en cualquier visita a una web, GitHub ve tu dirección IP. Puedes desactivar la búsqueda
automática pulsando la versión al pie de la página.

## Colabora

Este proyecto es de la comunidad y toda ayuda es bienvenida: ideas, reportes de errores, traducciones, documentación y
código.

1. Para proponer algo o reportar un error, abre un
   [issue](https://github.com/leggin2020/Local-Audio-TTS-Community/issues).
2. Para contribuir con código, haz un *fork*, crea una rama y envía un *pull request* que explique qué cambia y por qué.
3. Pon a tus *commits* un título que cualquiera entienda: aparece en **Novedades** cuando la aplicación anuncia la versión.
4. Antes de enviarlo, ejecuta las pruebas. Las dos primeras no necesitan nada más, la tercera usa la aplicación abierta y la
   cuarta necesita git:

```powershell
.venv\Scripts\python.exe tests\test_text.py
.venv\Scripts\python.exe tests\test_expression.py
.venv\Scripts\python.exe tests\test_api.py
.venv\Scripts\python.exe tests\test_update.py
```

Todo lo que entra en la rama `main` de este repositorio se ofrece como actualización a quienes usan la aplicación.

| Carpeta | Contenido |
|---|---|
| `app\` | Servidor (biblioteca estándar de Python), motor de voz, emoción (`expression.py`), texto y actualizaciones |
| `app\web\` | Interfaz en HTML, CSS y JavaScript, sin dependencias |
| `installer\` | Instalador: ventana, pasos y textos en ambos idiomas |
| `tests\` | Pruebas, medición de rendimiento y un servidor simulado para trabajar sin el modelo |

## Créditos y licencias

**Local Audio TTS** es un proyecto de **OLLERDev**: [ollerdev.com](https://ollerdev.com) ·
[softprimeplus@gmail.com](mailto:softprimeplus@gmail.com)

- **La aplicación web, el instalador y el resto del código de este repositorio** tienen [licencia MIT](LICENSE): puedes
  usarlos, modificarlos y compartirlos si conservas el aviso de OLLERDev.
- **El modelo NeuTTS Mini 1 y su motor** son de [Neuphonic](https://neuphonic.com) y no están incluidos en este repositorio;
  el instalador los descarga. El modelo usa la
  [NeuTTS Open License 1.1](https://github.com/neuphonic/neutts/blob/main/LICENSE): gratis para investigación y uso no
  comercial, y para uso comercial de entidades con ingresos anuales menores de 1 millón de dólares. Esa condición vale
  también para el audio que generes. Léela antes de usarlo en tu organización.
- **Las voces incluidas** provienen de FLEURS (CC BY 4.0) y Common Voice (CC0), según las
  [atribuciones de Neuphonic](https://github.com/neuphonic/neutts/blob/main/neutts/voices/VOICES.md).
- La idea de la interfaz se inspiró en [neutts-gui](https://github.com/amrrs/neutts-gui), para Mac. Este proyecto se
  escribió desde cero para Windows.

Local Audio TTS es independiente: no está afiliado a Neuphonic ni a Hugging Face.
