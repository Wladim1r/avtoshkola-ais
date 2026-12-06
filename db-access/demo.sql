\set ON_ERROR_STOP on
BEGIN;
SELECT current_database(), current_user;
DO $$
BEGIN
    IF current_user <> 'school_app' THEN
        RAISE EXCEPTION 'Запустите проверку под school_app';
    END IF;
    BEGIN
        CREATE TABLE public.lab3_ddl_probe (id integer);
        RAISE EXCEPTION 'Ошибка настройки: school_app разрешено создавать таблицы';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'OK: создание таблицы в public запрещено';
    END;
END;
$$;

DO $$
DECLARE
    demo_car uuid := gen_random_uuid();
    demo_instructor uuid := gen_random_uuid();
    start_time timestamptz := TIMESTAMPTZ '2030-01-15 10:00:00+03';
BEGIN
    INSERT INTO public.car (id, plate, model, category, active)
    VALUES (demo_car, left(demo_car::text, 12), 'Учебная машина', 'B', true);
    INSERT INTO public.instructor (id, full_name, categories, status)
    VALUES (demo_instructor, 'Учебный инструктор', '["B"]', 'working');
    INSERT INTO public.lesson
        (id, kind, starts_at, ends_at, duration, instructor_id, car_id, status)
    VALUES (gen_random_uuid(), 'driving', start_time, start_time + interval '1 hour',
            1, demo_instructor, demo_car, 'planned');
    RAISE NOTICE 'OK: первое занятие записано';
    BEGIN
        INSERT INTO public.lesson
            (id, kind, starts_at, ends_at, duration, instructor_id, car_id, status)
        VALUES (gen_random_uuid(), 'driving', start_time, start_time + interval '1 hour',
                1, demo_instructor, demo_car, 'planned');
        RAISE EXCEPTION 'Ошибка проверки: пересечение расписания разрешено';
    EXCEPTION WHEN exclusion_violation THEN
        RAISE NOTICE 'OK: повторное занятие на это время отклонено';
    END;
END;
$$;
SELECT id, starts_at, ends_at FROM public.lesson
WHERE car_id IN (SELECT id FROM public.car WHERE model = 'Учебная машина')
ORDER BY starts_at LIMIT 5;
ROLLBACK;
