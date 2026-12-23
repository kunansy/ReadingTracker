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
  listId: string;

  items: readonly ComboboxItem[];

  highlight: number;
  setHighlight: React.Dispatch<React.SetStateAction<number>>;
  firstHighlight: number;

  multiple: boolean;
  freeText: boolean;

  selected: string[];
  select: (v: string) => void;
  remove: (v: string) => void;
};

type ComboboxItem = {
  value: string;
  label: string;
  isCreate: boolean;
};

const NO_HIGHLIGHT = -1;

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
  /** Every edit calls `onChange` with the text; the options are only hints to complete it. */
  freeText?: boolean;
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
  const freeText = props.multiple !== true && props.freeText === true;
  const firstHighlight = freeText ? NO_HIGHLIGHT : 0;
  const maxSelected = props.multiple === true ? props.maxSelected : undefined;

  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const noticeId = useId();
  const listId = useId();

  const changeInput = (raw: string) => {
    const sanitized = sanitizeInput(raw);
    setInput(sanitized.value);
    setNotice(sanitized.notice);
    if (props.multiple !== true && freeText) {
      props.onChange(sanitized.value);
      return;
    }
    if (
      props.multiple !== true &&
      props.clearOnErase === true &&
      sanitized.value === "" &&
      props.value !== ""
    ) {
      props.onChange("");
    }
  };
  const [highlight, setHighlight] = useState(firstHighlight);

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
          optionLabel(o).toLowerCase().includes(input.toLowerCase())) &&
        (!multiple || !selected.includes(o)),
    );
  }, [options, input, multiple, selected, optionLabel]);

  const created = toCreated(input);
  const isFull = maxSelected !== undefined && selected.length >= maxSelected;
  const shownNotice = notice ?? (isFull ? `At most ${maxSelected} items can be selected` : null);

  const canCreate =
    !isFull &&
    allowCreate &&
    created.length > 0 &&
    !options.some((o) => o.toLowerCase() === created.toLowerCase()) &&
    !selected.some((s) => s.toLowerCase() === created.toLowerCase());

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
    if (freeText) {
      setHighlight(firstHighlight);
    }
  };

  const remove = (v: string) => {
    if (!multiple) {
      return;
    }

    props.onChange(selected.filter((s) => s !== v));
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
        listId,
        items,
        highlight,
        setHighlight,
        firstHighlight,
        multiple,
        freeText,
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

function optionId(listId: string, index: number): string {
  return `${listId}-option-${index}`;
}

type ComboboxInputProps = Pick<
  React.InputHTMLAttributes<HTMLInputElement>,
  | "placeholder"
  | "id"
  | "title"
  | "className"
  | "type"
  | "maxLength"
  | "aria-label"
  | "aria-labelledby"
>;

export function ComboboxInput({
  placeholder,
  id,
  title,
  className,
  type,
  maxLength,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
}: ComboboxInputProps) {
  const {
    input,
    changeInput,
    notice,
    noticeId,
    listId,
    open,
    setOpen,
    highlight,
    setHighlight,
    firstHighlight,
    items,
    select,
    multiple,
    freeText,
    selected,
    remove,
  } = useComboboxCtx();

  const isExpanded = open && items.length > 0;
  const isHighlighted = isExpanded && highlight >= 0 && highlight < items.length;

  const moveHighlight = (index: number) => {
    setHighlight(index);
    document.getElementById(optionId(listId, index))?.scrollIntoView({ block: "nearest" });
  };

  return (
    <div className={`${className ?? "input"} combobox__field`}>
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
        type={type}
        maxLength={maxLength}
        className="combobox__input"
        value={input}
        placeholder={placeholder}
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        aria-describedby={notice ? noticeId : undefined}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={isExpanded}
        aria-controls={isExpanded ? listId : undefined}
        aria-activedescendant={isHighlighted ? optionId(listId, highlight) : undefined}
        autoComplete="off"
        onFocus={() => {
          setOpen(true);
          setHighlight(firstHighlight);
        }}
        onClick={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onChange={(e) => {
          changeInput(e.target.value);
          setOpen(true);
          setHighlight(firstHighlight);
        }}
        onKeyDown={(e) => {
          const lastSelected = selected.at(-1);
          if (e.key === "Backspace" && multiple && !input && lastSelected !== undefined) {
            remove(lastSelected);
          }

          if (!open) return;

          if (e.key === "Escape") {
            // Escape clears a search input: with the list open it only closes the list.
            if (isExpanded) e.preventDefault();
            setOpen(false);
          }

          if (e.key === "ArrowDown") {
            e.preventDefault();
            moveHighlight(Math.max(Math.min(highlight + 1, items.length - 1), firstHighlight));
          }

          if (e.key === "ArrowUp") {
            e.preventDefault();
            moveHighlight(Math.max(highlight - 1, firstHighlight));
          }

          if (e.key === "Enter") {
            if (freeText && !isHighlighted) {
              setOpen(false);
              return;
            }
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

/** The label with the part that matches the typed text marked. */
function OptionLabel({ label, query }: { label: string; query: string }) {
  const lowered = label.toLowerCase();
  const start = lowered.indexOf(query.toLowerCase());
  // Lowering the case may change the length ("İ"), and then the indexes do not fit the label.
  if (!query || start === -1 || lowered.length !== label.length) {
    return label;
  }

  const end = start + query.length;
  return (
    <span>
      {label.slice(0, start)}
      <mark>{label.slice(start, end)}</mark>
      {label.slice(end)}
    </span>
  );
}

export function ComboboxList() {
  const { open, input, items, highlight, setHighlight, freeText, select, listId } =
    useComboboxCtx();

  if (!open || items.length === 0) return null;

  return (
    <div
      className="combobox__list"
      id={listId}
      role="listbox"
      tabIndex={-1}
      // A press on the list or its scrollbar must not take the focus, which would close the list.
      onMouseDown={(e) => e.preventDefault()}
    >
      {items.map((item, i) => (
        // The input handles the keys for every option.
        // eslint-disable-next-line jsx-a11y/click-events-have-key-events
        <div
          key={item.isCreate ? "\u0000create" : item.value}
          className={
            item.isCreate ? "combobox__option combobox__option--create" : "combobox__option"
          }
          id={optionId(listId, i)}
          role="option"
          aria-selected={i === highlight}
          // Focus stays in the input: the keyboard reaches an option through aria-activedescendant.
          tabIndex={-1}
          data-highlighted={i === highlight}
          onMouseEnter={() => {
            // The list may open under a resting pointer, and Enter must still submit the free text.
            if (!freeText) setHighlight(i);
          }}
          onClick={() => select(item.value)}
        >
          {item.isCreate ? item.label : <OptionLabel label={item.label} query={input} />}
        </div>
      ))}
    </div>
  );
}
