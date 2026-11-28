// The few values several modules share.
export const state = {
  lastData: null, // the most recent snapshot, used to fill the doctor lists in the forms
  hasData: false, // whether any data has arrived yet (changes the wording of error messages)
  demo: false,    // sample-data mode: nothing is fetched and actions are switched off
};
