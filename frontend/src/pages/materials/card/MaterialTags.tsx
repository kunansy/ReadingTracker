interface MaterialTagsProps {
  tags: readonly string[];
}

export function MaterialTags({ tags }: MaterialTagsProps) {
  if (tags.length === 0) {
    return null;
  }
  return (
    <ul className="material-tags" aria-label="Tags">
      {tags.map((tag) => (
        <li key={tag}>{tag}</li>
      ))}
    </ul>
  );
}
