import PropTypes from 'prop-types';
import { Autocomplete, Chip, TextField } from '@mui/material';

// Phase 2.2: chip multi-select for tags with create-on-type
// (freeSolo). Values are normalized to lowercase names by the API.
export default function TagInput({ value = [], onChange, allTags = [], label = 'Tags' }) {
  return (
    <Autocomplete
      multiple
      freeSolo
      options={allTags.map(tag => tag.name)}
      value={value}
      onChange={(_event, next) => onChange(next.map(v => String(v).trim().toLowerCase()).filter(Boolean))}
      renderTags={(tagValues, getTagProps) => tagValues.map((option, index) => (
        <Chip size="small" label={option} {...getTagProps({ index })} key={option} />
      ))}
      renderInput={params => <TextField {...params} label={label} helperText="Type and press Enter to add" />}
    />
  );
}

TagInput.propTypes = {
  value: PropTypes.arrayOf(PropTypes.string),
  onChange: PropTypes.func.isRequired,
  allTags: PropTypes.arrayOf(PropTypes.shape({ id: PropTypes.number, name: PropTypes.string })),
  label: PropTypes.string,
};
