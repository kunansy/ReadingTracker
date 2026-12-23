import { materialTypesEnumValues } from "../api/schema";
import { ComboboxInput, ComboboxList, ComboboxRoot } from "../components/Combobox";
import { sanitizeTagInput, toTag } from "../tags";
import { MATERIAL_SEARCH_MAX_LENGTH, type MaterialSearch } from "./search";

type Props = {
  value: MaterialSearch;
  onChange: (next: MaterialSearch) => void;
  tags: readonly string[];
  authors: readonly string[];
  /** The suggestions are optional: the search works without them. */
  suggestionsError: Error | null;
};

export function MaterialSearchFields({ value, onChange, tags, authors, suggestionsError }: Props) {
  return (
    <>
      <input
        type="search"
        className="input"
        aria-label="Title"
        placeholder="Enter a material title"
        maxLength={MATERIAL_SEARCH_MAX_LENGTH}
        value={value.title_query}
        onChange={(e) => {
          onChange({ ...value, title_query: e.target.value });
        }}
      />

      <ComboboxRoot
        value={value.author}
        onChange={(v) => {
          onChange({ ...value, author: v });
        }}
        options={authors}
        freeText
      >
        <ComboboxInput
          type="search"
          aria-label="Author"
          placeholder="Enter an author"
          maxLength={MATERIAL_SEARCH_MAX_LENGTH}
        />
        <ComboboxList />
      </ComboboxRoot>

      <ComboboxRoot
        value={value.material_type}
        onChange={(v) => {
          onChange({ ...value, material_type: v });
        }}
        options={materialTypesEnumValues}
        clearOnErase
      >
        <ComboboxInput
          type="search"
          aria-label="Material type"
          placeholder="Enter a material type"
        />
        <ComboboxList />
      </ComboboxRoot>

      <ComboboxRoot
        value={value.tags_query}
        onChange={(v) => {
          onChange({ ...value, tags_query: v });
        }}
        options={tags}
        multiple
        allowCreate
        sanitizeInput={sanitizeTagInput}
        toCreated={toTag}
      >
        <ComboboxInput aria-label="Tags" placeholder="Enter material tags" />
        <ComboboxList />
      </ComboboxRoot>

      {suggestionsError ? (
        <p className="error" role="alert">
          Suggestions unavailable: {suggestionsError.message}
        </p>
      ) : null}
    </>
  );
}
