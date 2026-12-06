import React, {
    createContext,
    useContext,
    useMemo,
    useState,
    useRef,
    useEffect,
    useId,
    ReactNode,
} from "react";

import type { SanitizedInput } from "../tags";

type ComboboxContextType = {
    open: boolean;
    setOpen: (v: boolean) => void;

    input: string;
    changeInput: (raw: string) => void;
    notice: string | null;
    noticeId: string;

    items: readonly ComboboxItem[];

    highlight: number;
    setHighlight: React.Dispatch<React.SetStateAction<number>>;

    multiple: boolean;

    selected: string[];
    select: (v: string) => void;
    remove: (v: string) => void;
};

type ComboboxItem = {
    value: string;
    label: string;
    isCreate: boolean;
};

const keepInput = (raw: string): SanitizedInput => ({ value: raw, notice: null });
const trimInput = (input: string) => input.trim();

const ComboboxContext = createContext<ComboboxContextType | null>(null);

function useComboboxCtx() {
    const ctx = useContext(ComboboxContext);
    if (!ctx) throw new Error("Combobox components must be inside ComboboxRoot");
    return ctx;
}

type BaseProps = {
    children: ReactNode;
    options: readonly string[];
    getOptionLabel?: (opt: string) => string;
    allowCreate?: boolean;
    sanitizeInput?: (raw: string) => SanitizedInput;
    toCreated?: (input: string) => string;
};

type SingleProps = BaseProps & {
    multiple?: false;

    value: string;
    onChange: (v: string) => void;
    /** Erasing the text calls `onChange("")`: for filters, where no choice is a valid state. */
    clearOnErase?: boolean;
};

type MultiProps = BaseProps & {
    multiple: true;

    value: string[];
    onChange: (v: string[]) => void;
    maxSelected?: number;
};

type RootProps = SingleProps | MultiProps;

export function ComboboxRoot(props: RootProps) {
    const {
        children,
        options,
        getOptionLabel,
        allowCreate = false,
        sanitizeInput = keepInput,
        toCreated = trimInput,
    } = props;

    const multiple = props.multiple === true;
    const maxSelected = props.multiple === true ? props.maxSelected : undefined;

    const [open, setOpen] = useState(false);
    const [input, setInput] = useState("");
    const [notice, setNotice] = useState<string | null>(null);
    const noticeId = useId();

    const changeInput = (raw: string) => {
        const sanitized = sanitizeInput(raw);
        setInput(sanitized.value);
        setNotice(sanitized.notice);
        if (
            props.multiple !== true &&
            props.clearOnErase === true &&
            sanitized.value === "" &&
            props.value !== ""
        ) {
            props.onChange("");
        }
    };
    const [highlight, setHighlight] = useState(0);

    const ref = useRef<HTMLDivElement>(null);

    const optionLabel = useMemo(() => {
        return getOptionLabel ?? ((opt: string) => opt);
    }, [getOptionLabel]);

    const selected = useMemo<string[]>(() => {
        if (multiple) {
            return props.value;
        }

        return props.value ? [props.value] : [];
    }, [multiple, props.value]);

    const filtered = useMemo(() => {
        return options.filter(
            (o) =>
                (o.toLowerCase().includes(input.toLowerCase()) ||
                    optionLabel(o)
                        .toLowerCase()
                        .includes(input.toLowerCase())) &&
                (!multiple || !selected.includes(o)),
        );
    }, [
        options,
        input,
        multiple,
        selected,
        optionLabel,
    ]);

    const created = toCreated(input);
    const isFull = maxSelected !== undefined && selected.length >= maxSelected;
    const shownNotice = notice ?? (isFull ? `At most ${maxSelected} items can be selected` : null);

    const canCreate =
        !isFull &&
        allowCreate &&
        created.length > 0 &&
        !options.some(
            (o) =>
                o.toLowerCase() ===
                created.toLowerCase(),
        ) &&
        !selected.some(
            (s) =>
                s.toLowerCase() ===
                created.toLowerCase(),
        );

    const items = useMemo<ComboboxItem[]>(() => {
        const matching = filtered.map((value) => ({
            value,
            label: optionLabel(value),
            isCreate: false,
        }));
        if (!canCreate) {
            return matching;
        }
        return [{ value: created, label: `Create: "${created}"`, isCreate: true }, ...matching];
    }, [filtered, optionLabel, canCreate, created]);

    const select = (v: string) => {
        if (multiple) {
            if (isFull) {
                return;
            }
            props.onChange([...selected, v]);
            setInput("");
            setNotice(null);
            return;
        }

        props.onChange(v);
        setInput(optionLabel(v));
        setOpen(false);
    };

    const remove = (v: string) => {
        if (!multiple) {
            return;
        }

        props.onChange(
            selected.filter((s) => s !== v),
        );
    };

    useEffect(() => {
        const handler = (e: MouseEvent) => {
            if (!ref.current?.contains(e.target as Node)) {
                setOpen(false);
            }
        };
        document.addEventListener("click", handler);
        return () => document.removeEventListener("click", handler);
    }, []);

    useEffect(() => {
        if (!multiple) {
            setInput(selected[0] ? optionLabel(selected[0]) : "");
        }
    }, [selected, multiple, optionLabel]);

    return (
        <ComboboxContext.Provider
            value={{
                open,
                setOpen,
                input,
                changeInput,
                notice: shownNotice,
                noticeId,
                items,
                highlight,
                setHighlight,
                multiple,
                selected,
                select,
                remove,
            }}
        >
            <div ref={ref} className="combobox">
                {children}
            </div>
        </ComboboxContext.Provider>
    );
}

type ComboboxInputProps = Pick<
    React.InputHTMLAttributes<HTMLInputElement>,
    "placeholder" | "id" | "title" | "className" | "aria-label" | "aria-labelledby"
>;

export function ComboboxInput({
    placeholder,
    id,
    title,
    className,
    "aria-label": ariaLabel,
    "aria-labelledby": ariaLabelledBy,
}: ComboboxInputProps) {
    const {
        input,
        changeInput,
        notice,
        noticeId,
        open,
        setOpen,
        highlight,
        setHighlight,
        items,
        select,
        multiple,
        selected,
        remove,
    } = useComboboxCtx();

    return (
        <div
            className={`${className ?? "input"} combobox__field`}
        >
            {multiple &&
                selected.map((tag) => (
                    <button
                        key={tag}
                        type="button"
                        className="combobox__chip"
                        aria-label={`Remove ${tag}`}
                        onClick={() => remove(tag)}
                    >
                        {tag} ×
                    </button>
                ))}

            <input
                id={id}
                title={title}
                className="combobox__input"
                value={input}
                placeholder={placeholder}
                aria-label={ariaLabel}
                aria-labelledby={ariaLabelledBy}
                aria-describedby={notice ? noticeId : undefined}
                onFocus={() => setOpen(true)}
                onChange={(e) => {
                    changeInput(e.target.value);
                    setOpen(true);
                    setHighlight(0);
                }}
                onKeyDown={(e) => {
                    const lastSelected = selected.at(-1);
                    if (e.key === "Backspace" && multiple && !input && lastSelected !== undefined) {
                        remove(lastSelected);
                    }

                    if (!open) return;

                    if (e.key === "Escape") {
                        setOpen(false);
                    }

                    if (e.key === "ArrowDown") {
                        e.preventDefault();
                        setHighlight((h) => Math.max(Math.min(h + 1, items.length - 1), 0));
                    }

                    if (e.key === "ArrowUp") {
                        e.preventDefault();
                        setHighlight((h) => Math.max(h - 1, 0));
                    }

                    if (e.key === "Enter") {
                        e.preventDefault();

                        const item = items[highlight];
                        if (item) {
                            select(item.value);
                        }
                    }
                }}
            />
            <small id={noticeId} aria-live="polite" className="combobox__notice">
                {notice}
            </small>
        </div>
    );
}

export function ComboboxList() {
    const { open, items, highlight, setHighlight, select } = useComboboxCtx();

    if (!open || items.length === 0) return null;

    return (
        <div className="combobox__list">
            {items.map((item, i) => (
                <div
                    key={item.isCreate ? "\u0000create" : item.value}
                    className={
                        item.isCreate
                            ? "combobox__option combobox__option--create"
                            : "combobox__option"
                    }
                    data-highlighted={i === highlight}
                    onMouseEnter={() => setHighlight(i)}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => select(item.value)}
                >
                    {item.label}
                </div>
            ))}
        </div>
    );
}
