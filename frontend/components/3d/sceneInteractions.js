export const dispatchSceneEntitySelection = ({ event, entity, onSelect, placementMode }) => {
  if (placementMode) {
    event.stopPropagation();
    return;
  }
  onSelect(entity, event);
};
