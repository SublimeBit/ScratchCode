# ScratchCode V1 (scrcode.py)

20.10 изменено: для функций, комментариев компиляция работает с багами в 1 версии

это языковое представление project.json файла, коротко говоря можно назвать языком программированием или простым ast.

Я создал с помощью нейросети, но сам синтаксис самому придумал. Он простой и интуитивно понятный для изучения.

Сама первая версия скретч кода с лицензией MIT, состоит из 755 строк кода пайтона без зависимостей, которая запуститься на любом устройстве с поддержкой Python 3.8+

## Какие у него особенности?

* **Напрямую использует Scratch JSON api** строгая грамматика с синтаксисом `opcode(FIELD type/nothing name, input value)` филдсы с капсом(могут быть типы var, brd, list, costume, и тд), инпуты без него, использует вложенные филдсы и инпуты
* **Модульное разделение кода** при обычной декомпиляции разделяет на `Stage.scrcode` и на кода спрайтов `{ИмяСпрайта}.scrcode` с папкой `media`, но с помощью предпроцессоров #(Stage) и #(Sprite "") можно менять на какие угодно названия кода, или использовать однофайловый аргумент при декомпиляции `--onefile` получится файл `main.scrcode`
* **Ассеты** можно использовать обычные имена для файлов, а компилятор самостоятельно вычислит MD5 или не использовать файлы для спрайтов вовсе(компилятор сам может нарисовать квадрат)
* **Автоматическая раскладка кода** не обязательно каждому коду прописывать предпроцессор растояние блока `#(x,y)` можно использовать для разметки `#(auto)` или `#(code)`

## Как им пользоваться?

* Cкачайте исходный код `scrcode.py`
* Пропишите команду если вы рядом с файлом `python scrcode.py` или `scrcode` (Также можете глобально в PATH добавить)
* Он пропишет: `Usage: scrcode <comp|decomp|file-md5> [src] [dst] [--project] [--onefile] [--withoutMedia] [-r]`

* comp отвечает за компиляцию файла
* decomp за декомпиляцию
* file-md5 дополнительно добавил для генерации MD5 названия

* --project собирает только `project.json`
* -r улучшает `project.json`, добавляя ему отступы (при comp работает вместе с --project, при decomp создает читаемый json)
* --onefile декомпилирует весь проект в один `main.scrcode`
* --withoutMedia не извлекает медиафайлы при декомпиляции

!!!Обратите внимание что передавать при компиляции и декомпиляции!!!

```bash
python scrcode.py decomp "testgame2.sb3" "test2"
python scrcode.py comp "test2" "testgame2.sb3"
```
*При декомпиляции сначала идет файл sb3/sprite3, и позже папка. При компиляции наоборот

## Пример синтаксиса
<img width="475" height="352" alt="image" src="https://github.com/user-attachments/assets/e621f673-5a83-4797-a7aa-eed60dc5e87f" />&nbsp;

Простой Hello World:
```c
#(Stage)#(Sprite "HelloWorld")#(code)
event.whenflagclicked()
looks.say(message "Hello World!")
```


Также скретч код позволяет в одну строку всё перенести:
```c
#(Stage)#(Sprite "HelloWorld")#(code) event.whenflagclicked() looks.say(message "Hello World!")
```

<img width="399" height="301" alt="image" src="https://github.com/user-attachments/assets/d40b5fd6-0cca-4049-be74-bec05a620cd7" />&nbsp;

Небольшая пинг-понг игра(без текстур):
```c
#(Stage)
#(data)
var "Score" = 0
var "Speed" = 7

#(monitors)
data.variable(params {VARIABLE "Score"}, x 10, y 10, visible true)

#(code)
event.whenflagclicked()
	data.setvariableto(VARIABLE var "Score", value "0")
	data.setvariableto(VARIABLE var "Speed", value "7")

#(Sprite "Paddle")
#(others)
x = 0
y = -150
size = 100

#(code)
event.whenflagclicked()
	motion.gotoxy(x "0", y "-150")
	looks.setsizeto(size "160")
	looks.seteffectto(EFFECT "COLOR", value "40") // что-то похожее на розовую платформу
	control.forever(
		substack {
			control.if(
				condition {
					sensing.keypressed(
						key_option {sensing.keyoptions(KEY_OPTION "right arrow")}
					)
				},
				substack {
					motion.changexby(dx "12")
				}
			)
			control.if(
				condition {
					sensing.keypressed(
						key_option {sensing.keyoptions(KEY_OPTION "left arrow")}
					)
				},
				substack {
					motion.changexby(dx "-12")
				}
			)
		}
	)

#(Sprite "Ball")
#(others)
x = 0
y = 100
size = 50
direction = 135

#(code)
event.whenflagclicked()
	motion.gotoxy(x "0", y "100")
	motion.pointindirection(
		direction {operator.random(from "130", to "230")}
	)
	looks.setsizeto(size "50")
	looks.seteffectto(EFFECT "COLOR", value "15") // что-то похожее на мяч
	control.forever(
		substack {
			motion.movesteps(steps var "Speed")
			motion.ifonedgebounce()
			control.if(
				condition {
					sensing.touchingobject(
						touchingobjectmenu {sensing.touchingobjectmenu(TOUCHINGOBJECTMENU "Paddle")}
					)
				},
				substack {
					motion.pointindirection(
						direction {operator.random(from "-45", to "45")}
					)
					data.changevariableby(VARIABLE var "Score", value "1")
					data.changevariableby(VARIABLE var "Speed", value "0.5")
				}
			)
			control.if(
				condition {
					operator.lt(
						operand1 {motion.yposition()},
						operand2 "-170"
					)
				},
				substack {
					looks.sayforsecs(message "Game Over!", secs "1.5")
					control.stop(STOP_OPTION "all")
				}
			)
		}
	)
```

### Основные правила языка

* **Переключение контекста:** `#(Stage)` или `#(Sprite "Имя")`.
* **Секции данных:** `#(data)`, `#(media)`, `#(others)`, `#(extensions)`, `#(meta)`, `#(comments)`, `#(monitors)`.
* **Позиция скрипта:** `#(x, y)` для явных координат или `#(code)` / `#(auto)` для автоматического сдвига.
* **Аргументы блоков opcode():**
  * (`VARIABLE`, `KEY_OPTION`, и тд) — записываются в `fields`
  * (`value`, `dx`, `substack`, и тд) — записываются в `inputs`
