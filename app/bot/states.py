from aiogram.fsm.state import State, StatesGroup


class RegStates(StatesGroup):
    """Регистрация (раздел 12.3 ТЗ). Порядок шагов задан в routers/user/registration.py."""

    age_confirm = State()
    gender = State()
    looking_for = State()
    nickname = State()
    age = State()
    group = State()
    description = State()
    photos = State()
    confirm = State()


class EditStates(StatesGroup):
    """Правка анкеты. Пол и «кого показывать» меняются кнопками, состояний не требуют."""

    nickname = State()
    age = State()
    group = State()
    description = State()
    photos = State()


class ComplaintStates(StatesGroup):
    """Жалоба с причиной «Другое»: ждём необязательный комментарий."""

    comment = State()


class WriteStates(StatesGroup):
    """«💌 Написать»: ждём текст сообщения, которое уйдёт вместе с оценкой."""

    text = State()


class ModStates(StatesGroup):
    comment = State()  # внутренний комментарий к решению по жалобе
    search = State()  # поиск анкеты по @username или ID
    write = State()  # сообщение пользователю от модератора
    ticket_reply = State()  # ответ в Тех. поддержке


class AdminStates(StatesGroup):
    moderator = State()  # ввод @username или ID нового модератора
    setting = State()  # ввод нового значения настройки
    broadcast = State()  # текст рассылки


class SupportStates(StatesGroup):
    """Тех. поддержка: человек пишет новое обращение или дописывает в существующее."""

    new = State()
    reply = State()
