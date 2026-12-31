const demos = {
  1: {
    summary: 'Review safe lab use around the VisionFX camera, LineFX conveyor and ESP32-S3 controller.',
    steps: [['Review', 'Follow the lab safety rules and identify approved power points with the instructor.'], ['Check', 'Identify the VisionFX camera, LineFX conveyor boundaries, ESP32-S3 controller and safe cable routes.'], ['Practise', 'Review the evacuation route and assembly point, then record the supervised drill activity.']],
    evidence: 'Safety checklist covering camera, conveyor, controller and drill walk-through.'
  },
  2: {
    summary: 'Organise a small image dataset and add its first labels.',
    steps: [['Capture', 'Take a sample photo with the VisionFX camera.'], ['Organise', 'Create a clear folder structure and sort the image into the dataset.'], ['Label', 'Add a first image label and check that the zipped archive opens correctly.']],
    evidence: 'Organised, labelled dataset folder with a checked archive.'
  },
  3: {
    summary: 'Prepare and verify the AI workstation and connected training kits.',
    steps: [['Inspect', 'Check workstation details, installed software and available development tools.'], ['Prepare', 'Review storage devices and the software and driver setup.'], ['Verify', 'Record the observed firmware version against the trainer reference.']],
    evidence: 'Workstation and software verification report.'
  },
  4: {
    summary: 'Turn a LineFX production log into a clean, useful summary.',
    steps: [['Load', 'Enter production readings or import an exported CSV.'], ['Clean', 'Check dates, counts, status values and duplicate rows.'], ['Summarise', 'Review functions, hourly pivots, shift pivots and the production chart.']],
    evidence: 'Cleaned production log with pivot summaries.'
  },
  5: {
    summary: 'Use built-in Python modules with LineFX controller readings.',
    steps: [['Connect', 'Choose the configured USB serial connection for the controller.'], ['Read', 'Use a Python module to receive a sample part count and line status.'], ['Check', 'Handle a missing or malformed response and compare the output.']],
    evidence: 'Python exercise with tested controller-read examples.'
  },
  6: {
    summary: 'Build a SenseFX log-file cleaner that handles dates and exceptions.',
    steps: [['Inspect', 'Review a sample log folder and its date formats.'], ['Clean', 'Organise the files and normalize the date fields.'], ['Handle', 'Add exception handling and check the cleaned output.']],
    evidence: 'Log-cleaning program with sample input and output.'
  },
  7: {
    summary: 'Create a database and apply data integrity rules.',
    steps: [['Plan', 'Identify the records and fields needed for the example.'], ['Design', 'Create database tables with suitable keys and relationships.'], ['Validate', 'Apply integrity rules and test valid and invalid records.']],
    evidence: 'Database schema and integrity-check results.'
  },
  8: {
    summary: 'Store LineFX inspection results using database transactions.',
    steps: [['Prepare', 'Connect to the training database and inspect the result table.'], ['Insert', 'Add a sample LineFX inspection result within a transaction.'], ['Verify', 'Query the saved row and demonstrate rollback with a practice record.']],
    evidence: 'Transaction queries with verified results.'
  },
  9: {
    summary: 'Integrate and clean structured and unstructured data.',
    steps: [['Inspect', 'Compare a structured table with a sample unstructured source.'], ['Clean', 'Handle missing values, inconsistent formats and repeated records.'], ['Combine', 'Join the cleaned information and check the resulting dataset.']],
    evidence: 'Cleaned integrated dataset with a short validation summary.'
  },
  10: {
    summary: 'Visualise counts, rejects and speed from LineFX data over MQTT.',
    steps: [['Receive', 'Subscribe to the configured training MQTT feed.'], ['Plot', 'Display counts, rejects and speed in a simple chart.'], ['Explain', 'Point out a change in the line data and label the chart clearly.']],
    evidence: 'LineFX chart with clear labels and a brief explanation.'
  },
  11: {
    summary: 'Pre-process and transform data before analysis.',
    steps: [['Inspect', 'Review a sample SenseFX dataset and its field types.'], ['Prepare', 'Handle missing values and standardize selected fields.'], ['Transform', 'Apply a suitable transformation and check the result.']],
    evidence: 'Reproducible preprocessing steps and transformed data.'
  },
  12: {
    summary: 'Use SenseFX data to identify trends over time.',
    steps: [['Choose', 'Select a time-based measure and check its date range.'], ['Summarise', 'Group the readings into useful time intervals.'], ['Review', 'Plot the trend and describe the changes you observe.']],
    evidence: 'Trend chart with a short interpretation.'
  },
  13: {
    summary: 'Calculate and interpret common descriptive statistics.',
    steps: [['Select', 'Choose a numeric SenseFX field and check its values.'], ['Calculate', 'Find the mean, median, mode, variance and standard deviation.'], ['Interpret', 'Compare the measures and describe what they show.']],
    evidence: 'Statistics worksheet with a brief interpretation.'
  },
  14: {
    summary: 'Use clustering to explore similar records in SenseFX data.',
    steps: [['Prepare', 'Choose numeric fields and scale them when appropriate.'], ['Cluster', 'Run a clustering method on the prepared sample.'], ['Review', 'Compare the groups and note what features they share.']],
    evidence: 'Cluster assignments with a short comparison of the groups.'
  },
  15: {
    summary: 'Practise classification and review the model results.',
    steps: [['Prepare', 'Choose labelled SenseFX examples and define the target.'], ['Train', 'Fit a classification model using the prepared sample.'], ['Evaluate', 'Review predictions and summarize the model performance.']],
    evidence: 'Classification results with an evaluation summary.'
  },
  16: {
    summary: 'Follow an end-to-end predictive-maintenance example.',
    steps: [['Prepare', 'Load the approved pretrained model and sample sensor data.'], ['Predict', 'Review the model output and identify the predicted condition.'], ['Respond', 'Show the LineFX response in simulation or an approved supervised demo.']],
    evidence: 'Model test record and documented response outcome.'
  },
  17: {
    summary: 'Fine-tune a pretrained deep model and inspect its deployment result.',
    steps: [['Load', 'Open a pretrained model and the prepared training set on S2.'], ['Fine-tune', 'Train the model on the selected example classes.'], ['Deploy', 'Run the model on VisionFX and compare its output with evaluation results.']],
    evidence: 'Fine-tuned model with evaluation results.'
  },
  18: {
    summary: 'Turn consented spoken feedback into text and a sentiment result.',
    steps: [['Capture', 'Use an approved sample recording or consented feedback.'], ['Transcribe', 'Run speech-to-text with the VisionFX Suki assistant.'], ['Review', 'Inspect the transcript and sentiment result for a sample comment.']],
    evidence: 'Sentiment results from a consented sample.'
  },
  19: {
    summary: 'Classify documents, filter spam and explore offline translation.',
    steps: [['Classify', 'Load labelled sample documents and view their predicted categories.'], ['Filter', 'Run a spam example through the classifier and review its label.'], ['Translate', 'Open the offline translation demo and inspect a Telugu example if available.']],
    evidence: 'Document categories, spam example and translation sample.'
  },
  20: {
    summary: 'Capture and make simple image changes with OpenCV.',
    steps: [['Capture', 'Take or select a sample image from the VisionFX camera.'], ['Load', 'Read the image with OpenCV and inspect its dimensions.'], ['Transform', 'Resize and rotate it, then save the resulting image.']],
    evidence: 'Image-processing example with saved output.'
  },
  21: {
    summary: 'Find a part by colour and shape using VisionFX and RoboFX.',
    steps: [['Select', 'Choose a sample image and identify the target part colour.'], ['Detect', 'Apply a colour threshold, morphology and contour detection.'], ['Locate', 'Show the part position and review the RoboFX result.']],
    evidence: 'Contour-detection output with part position.'
  },
  22: {
    summary: 'Capture video and practise frame-based detection methods.',
    steps: [['Capture', 'Choose an approved sample clip or camera view.'], ['Process', 'Read the video as frames and run the selected detection method.'], ['Track', 'Review face detection, meanshift or camshift results across frames.']],
    evidence: 'Video-processing example with a short result note.'
  },
  23: {
    summary: 'Track moving parts and review pose and feature results.',
    steps: [['Observe', 'Start with an approved sample of parts moving on the conveyor.'], ['Detect', 'Review object detection and tracking results.'], ['Compare', 'Inspect pose estimation or feature matching on the same sample.']],
    evidence: 'Detection and tracking output with review notes.'
  },
  24: {
    summary: 'Inspect packaging labels and review reject counts on the edge AI station.',
    steps: [['Inspect', 'Run the approved sample packaging-label inspection.'], ['Count', 'Review accepted and rejected items in the inspection output.'], ['Compare', 'Open the plant-health screening example and compare its result.']],
    evidence: 'Inspection run log with pass and reject counts.'
  },
  25: {
    summary: 'Build a chatbot, test its responses and refine the interaction.',
    steps: [['Plan', 'Choose the chatbot purpose and define a small test set.'], ['Build', 'Connect the conversation flow and prepare a first version.'], ['Refine', 'Test responses, note failures and improve the chatbot.']],
    evidence: 'Tested chatbot with a short refinement log.'
  },
  26: {
    summary: 'Explore pre-trained large language models with responsible use.',
    steps: [['Understand', 'Review what a pre-trained language model can and cannot do.'], ['Test', 'Try a small set of appropriate prompts and check the responses.'], ['Use responsibly', 'Protect private information and verify important outputs.']],
    evidence: 'Prompt examples and a responsible-use checklist.'
  }
};

const number = Number(new URLSearchParams(location.search).get('session'));

async function loadDemo() {
  let session = null;
  try {
    const response = await fetch('sessions.json', { cache: 'no-store' });
    if (response.ok) {
      const sessions = await response.json();
      session = sessions.find(item => Number(item.number) === number) || null;
    }
  } catch (error) {
    console.warn('Unable to load session details.', error);
  }

  const demo = demos[number];
  if (!session || !demo) {
    document.title = 'Session demo | AIPA';
    document.querySelector('#demoEyebrow').textContent = 'SESSION DEMO';
    document.querySelector('#demoTitle').textContent = 'Demo not found';
    document.querySelector('#demoSummary').textContent = 'Return to the session list and choose a listed practical.';
    document.querySelector('#demoKit').textContent = '—';
    document.querySelector('#demoSteps').replaceChildren();
    document.querySelector('#demoEvidence').textContent = 'No walkthrough is available for this session.';
    return;
  }

  const label = `Session ${String(number).padStart(2, '0')}`;
  document.title = `${label} demo | AIPA`;
  document.querySelector('#demoEyebrow').textContent = `${label.toUpperCase()} · DEMO`;
  document.querySelector('#demoTitle').textContent = session.title;
  document.querySelector('#demoSummary').textContent = demo.summary;
  document.querySelector('#demoKit').textContent = session.kit;
  document.querySelector('#demoEvidence').textContent = demo.evidence;

  const steps = document.querySelector('#demoSteps');
  steps.replaceChildren();
  demo.steps.forEach((step, index) => {
    const card = document.createElement('article');
    card.className = 'demo-step';
    const numberLabel = document.createElement('span');
    numberLabel.className = 'step-number';
    numberLabel.textContent = String(index + 1).padStart(2, '0');
    const body = document.createElement('div');
    const heading = document.createElement('h3');
    heading.textContent = step[0];
    const text = document.createElement('p');
    text.textContent = step[1];
    body.append(heading, text);
    card.append(numberLabel, body);
    steps.append(card);
  });
}

loadDemo();
